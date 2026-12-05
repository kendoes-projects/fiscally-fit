"""Things done once each time the app starts, before it takes requests."""
import logging

from . import config, fieldcrypt, house, settings_store
from . import db as dbmod
from .seed import fill_groups, seed_categories
from .upgrade import claim_existing

log = logging.getLogger("finance")


def prepare() -> None:
    s = dbmod.SessionLocal()
    try:
        if config.DEMO_MODE:
            from sqlalchemy import select

            from .models import User
            if s.scalar(select(User.id).limit(1)) is None:
                from . import demo
                demo.create(s)
                log.info("Demo mode: filled the empty database with example data (sign in as alex / %s)", demo.DEMO_PASSWORD)
        claim_existing(s)        # databases from the single-user version: the first user owns existing data
        seed_categories(s)       # the default House categories
        fill_groups(s)           # category groups for older categories
        house.refresh_people(s)  # the two names on the House side
        try:  # once: file card payments / transfers already in the books
            from . import transfers
            if not settings_store.get(s, "transfers_scan_v1"):
                r = transfers.detect(s)
                settings_store.put(s, "transfers_scan_v1", str(r["filed"]))
                s.commit()
        except Exception:  # noqa: BLE001
            s.rollback()
            log.exception("First transfer scan failed")
    finally:
        s.close()
    try:  # seal private fields still stored in the clear (only does work the first time)
        fieldcrypt.encrypt_existing(dbmod.engine)
    except Exception:  # noqa: BLE001
        log.exception("Encrypting existing private fields failed; will try again next start")
