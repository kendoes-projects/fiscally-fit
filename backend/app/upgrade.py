"""One-time upgrade from the single-user version: the first user becomes the admin and owns existing personal data."""
import logging

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from .models import Account, Bill, Category, Goal, Notification, Receipt, RecurringOverride, Rule, Setting, User
from .settings_store import PER_USER

log = logging.getLogger("finance")


def drop_old_constraints(engine) -> None:
    if engine.dialect.name == "postgresql":
        with engine.begin() as c:
            c.execute(text("ALTER TABLE IF EXISTS categories DROP CONSTRAINT IF EXISTS categories_book_name_key"))


def claim_existing(db: Session) -> None:
    users = list(db.scalars(select(User).order_by(User.id)))
    if not users:
        return
    if all(u.is_admin is None for u in users):  # coming from the single-user version
        first = users[0]
        first.is_admin, first.house_access, first.house_slot, first.active = True, True, "a", True
        for u in users[1:]:
            u.is_admin, u.house_access, u.active = False, False, True
        log.info("Upgraded to multi-user: %s is the admin", first.username)
    for u in users:
        if u.active is None:
            u.active = True
    admin = next((u for u in users if u.is_admin), users[0])
    a = admin.id
    db.execute(update(Account).where(Account.owner_id.is_(None)).values(owner_id=a))
    db.execute(update(Category).where(Category.book == "personal", Category.owner_id.is_(None)).values(owner_id=a))
    db.execute(update(Rule).where(Rule.book == "personal", Rule.owner_id.is_(None)).values(owner_id=a))
    db.execute(update(Goal).where(Goal.owner_id.is_(None)).values(owner_id=a))
    db.execute(update(Bill).where(Bill.book == "personal", Bill.owner_id.is_(None)).values(owner_id=a))
    db.execute(update(Receipt).where(Receipt.owner_id.is_(None)).values(owner_id=a))
    db.execute(update(Notification).where(Notification.owner_id.is_(None)).values(owner_id=a))
    for o in db.scalars(select(RecurringOverride).where(RecurringOverride.owner_id.is_(None))):
        o.owner_id = a
        if o.key.startswith("personal|"):
            o.key = f"personal:{a}|" + o.key[len("personal|"):]
    # Settings that are now per person move to the admin.
    for key in PER_USER:
        old = db.get(Setting, key)
        if old is not None:
            if db.get(Setting, f"u{a}:{key}") is None:
                db.add(Setting(key=f"u{a}:{key}", value=old.value))
            db.delete(old)
    db.commit()
