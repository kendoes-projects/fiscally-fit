"""Encryption for the most private things Fiscally Fit stores: receipt photos, Home info files and photos, and your notes.

Each value is sealed with AES-256-GCM (a fresh random nonce every time) under a key derived from APP_SECRET, so a
copy of the database or a backup shows only scrambled bytes for these fields. The app reads and writes them as
normal; SQLAlchemy encrypts on the way in and decrypts on the way out.

Values written before this existed are still read as-is, and `encrypt_existing()` converts them once at startup.
Amounts, dates, payees and categories stay readable on purpose: search, totals, budgets and rules need them.
Keep APP_SECRET the same: without it these fields (and backups of them) can't be opened."""
import base64
import hashlib
import logging
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy import LargeBinary, Text, select
from sqlalchemy.types import TypeDecorator

from . import config

log = logging.getLogger(__name__)

MAGIC = b"LGE1"       # binary values: MAGIC + 12-byte nonce + ciphertext+tag
PREFIX = "enc1:"      # text values: PREFIX + base64(nonce + ciphertext+tag)
_aes: AESGCM | None = None
_for: str | None = None


def _cipher() -> AESGCM:
    global _aes, _for
    if _aes is None or _for != config.APP_SECRET:
        if not config.APP_SECRET:
            raise RuntimeError("APP_SECRET is not set")
        _aes, _for = AESGCM(hashlib.sha256(("fields-v1:" + config.APP_SECRET).encode()).digest()), config.APP_SECRET
    return _aes


def seal(data: bytes) -> bytes:
    nonce = os.urandom(12)
    return MAGIC + nonce + _cipher().encrypt(nonce, data, None)


def open_(blob: bytes) -> bytes:
    return _cipher().decrypt(blob[4:16], blob[16:], None)


def is_sealed(v) -> bool:
    if v is None:
        return True
    if isinstance(v, str):
        return v.startswith(PREFIX)
    return bytes(v[:4]) == MAGIC


class EncryptedBytes(TypeDecorator):
    impl = LargeBinary
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None or is_sealed(value):
            return value
        return seal(bytes(value))

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        value = bytes(value)
        if not value.startswith(MAGIC):
            return value  # written before encryption: converted at startup
        try:
            return open_(value)
        except InvalidTag:
            log.error("A stored file can't be decrypted (APP_SECRET changed?)")
            return b""


class EncryptedText(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None or value == "" or value.startswith(PREFIX):
            return value
        return PREFIX + base64.b64encode(seal(value.encode())[4:]).decode()

    def process_result_value(self, value, dialect):
        if not value or not value.startswith(PREFIX):
            return value
        try:
            return open_(MAGIC + base64.b64decode(value[len(PREFIX):])).decode()
        except (InvalidTag, ValueError):
            log.error("A stored note can't be decrypted (APP_SECRET changed?)")
            return "[can't be decrypted — APP_SECRET changed?]"


def fields():
    """(model, column name) for every encrypted field."""
    from .models import Asset, Item, Receipt, Transaction, VaultEntry, VaultFile
    return [(Receipt, "image"), (Receipt, "items_json"), (Receipt, "note"), (VaultFile, "data"), (Item, "photo"),
            (Transaction, "notes"), (VaultEntry, "notes"), (Asset, "notes")]


def encrypt_existing(engine) -> dict:
    """Seal any value still stored in the clear. Safe to run again: sealed values are skipped."""
    from sqlalchemy import MetaData, Table
    done: dict[str, int] = {}
    md = MetaData()
    with engine.begin() as conn:
        for model, col in fields():
            raw = Table(model.__tablename__, md, autoload_with=conn) if model.__tablename__ not in md.tables else md.tables[model.__tablename__]
            c, pk = raw.c[col], raw.c.id
            n = 0
            ids = [r[0] for r in conn.execute(select(pk).where(c.is_not(None)))]
            for i in range(0, len(ids), 200):
                for rid, val in conn.execute(select(pk, c).where(pk.in_(ids[i:i + 200]))):
                    if is_sealed(val) or val == "":
                        continue
                    new = seal(bytes(val)) if not isinstance(val, str) else EncryptedText().process_bind_param(val, None)
                    conn.execute(raw.update().where(pk == rid).values({col: new}))
                    n += 1
            if n:
                done[f"{model.__tablename__}.{col}"] = n
    if done:
        log.info("Encrypted existing private fields: %s", done)
    return done


def search_notes(db, q: str) -> list[int]:
    """Transaction ids whose (encrypted) note contains q. Notes can't be searched inside the database any more,
    so they're checked here after decrypting."""
    from .models import Transaction
    needle = q.lower()
    return [tid for tid, note in db.execute(select(Transaction.id, Transaction.notes).where(Transaction.notes.is_not(None)))
            if note and needle in note.lower()]
