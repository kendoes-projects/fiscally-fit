"""Two-step login: a 6-digit code from an authenticator app (Google Authenticator, 1Password, Authy, iOS Passwords)
on top of the password, plus one-time backup codes. Standard TOTP (RFC 6238): 30-second steps, SHA-1, 6 digits.

Also a simple lockout: too many wrong passwords or codes from one address in 15 minutes pauses logins from it,
which matters once Fiscally Fit can be reached from outside the house."""
import base64
import hashlib
import hmac
import io
import json
import secrets
import struct
import threading
import time
from urllib.parse import quote

from .security import decrypt, encrypt, hash_password, verify_password

STEP = 30
WINDOW = 1  # also accept the code just before / after, for phones with a slightly-off clock
_fails: dict[str, list[float]] = {}
_lock = threading.Lock()
MAX_FAILS, FAIL_WINDOW = 8, 15 * 60


def new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _code(secret: str, counter: int) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8))
    h = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    o = h[-1] & 0x0F
    return f"{(struct.unpack('>I', h[o:o + 4])[0] & 0x7FFFFFFF) % 1_000_000:06d}"


def check_code(secret: str, code: str, now: float | None = None) -> bool:
    code = "".join(ch for ch in str(code) if ch.isdigit())
    if len(code) != 6:
        return False
    t = int((now or time.time()) // STEP)
    return any(hmac.compare_digest(_code(secret, t + d), code) for d in range(-WINDOW, WINDOW + 1))


def uri(secret: str, username: str, issuer: str = "Fiscally Fit") -> str:
    return f"otpauth://totp/{quote(issuer)}:{quote(username)}?secret={secret}&issuer={quote(issuer)}&digits=6&period={STEP}"


def qr_svg(text: str) -> str:
    import segno
    buf = io.BytesIO()
    segno.make(text, error="m").save(buf, kind="svg", scale=5, border=2, dark="#1c1c1e", light="#ffffff")
    return buf.getvalue().decode()


def backup_codes(n: int = 8) -> tuple[list[str], str]:
    """Readable one-time codes, and how they're stored (hashed)."""
    codes = [f"{secrets.randbelow(10**4):04d}-{secrets.randbelow(10**4):04d}" for _ in range(n)]
    return codes, json.dumps([hash_password(c) for c in codes])


def use_backup(stored: str | None, code: str) -> str | None:
    """If the code is one of the unused backup codes, return the store without it."""
    code = code.strip()
    if not stored or "-" not in code:
        return None
    hashes = json.loads(stored)
    for i, h in enumerate(hashes):
        if verify_password(code, h):
            return json.dumps(hashes[:i] + hashes[i + 1:])
    return None


def secret_of(user) -> str | None:
    return decrypt(user.totp_secret) if user.totp_secret else None


def seal(secret: str) -> str:
    return encrypt(secret)


# ---- brute-force pause
def blocked(addr: str) -> int:
    """Seconds until this address may try again (0 = fine)."""
    now = time.time()
    with _lock:
        recent = [t for t in _fails.get(addr, []) if now - t < FAIL_WINDOW]
        _fails[addr] = recent
        return int(FAIL_WINDOW - (now - recent[0])) if len(recent) >= MAX_FAILS else 0


def tries(addr: str) -> int:
    """Failures from this address in the last FAIL_WINDOW."""
    now = time.time()
    with _lock:
        return sum(1 for t in _fails.get(addr, []) if now - t < FAIL_WINDOW)


def failed(addr: str) -> None:
    with _lock:
        _fails.setdefault(addr, []).append(time.time())


def cleared(addr: str) -> None:
    with _lock:
        _fails.pop(addr, None)
