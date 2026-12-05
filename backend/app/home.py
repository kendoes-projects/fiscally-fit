"""Household upkeep reminders and supplies (with photos and counts)."""
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, undefer

from .models import Chore, ChoreLog, Item, VaultEntry
from .stats import add_months

UNITS = ("days", "weeks", "months")
MAX_PHOTO = 3 * 1024 * 1024


def next_after(d: date, n: int, unit: str) -> date:
    if unit == "days":
        return d + timedelta(days=n)
    if unit == "weeks":
        return d + timedelta(weeks=n)
    return add_months(d, n)


def miles_left(c: Chore, odometer: int | None) -> int | None:
    if c.every_miles and odometer is not None and c.last_miles is not None:
        return c.last_miles + c.every_miles - odometer
    return None


def chore_status(c: Chore, today: date | None = None, odometer: int | None = None) -> str:
    """Whichever comes first: the date or (for car upkeep) the mileage."""
    today = today or date.today()
    left = miles_left(c, odometer)
    if c.next_due < today or (left is not None and left <= 0):
        return "overdue"
    span = (next_after(today, c.every_n, c.every_unit) - today).days
    soon = max(2, min(7, span // 4))
    if (c.next_due - today).days <= soon or (left is not None and left <= 500):
        return "soon"
    return "ok"


def chore_json(c: Chore, item: Item | None = None, db: Session | None = None) -> dict:
    today = date.today()
    vehicle = db.get(VaultEntry, c.vehicle_id) if (db is not None and c.vehicle_id) else None
    if db is not None and item is None and c.item_id:
        item = db.get(Item, c.item_id)
    odo = vehicle.odometer if vehicle else None
    return {"id": c.id, "name": c.name, "notes": c.notes, "every_n": c.every_n, "every_unit": c.every_unit,
            "last_done": c.last_done.isoformat() if c.last_done else None, "next_due": c.next_due.isoformat(),
            "days_left": (c.next_due - today).days, "status": chore_status(c, today, odo),
            "item_id": c.item_id, "item": item.name if item else None,
            "vehicle_id": c.vehicle_id, "vehicle": vehicle.name if vehicle else None, "every_miles": c.every_miles,
            "last_miles": c.last_miles, "miles_left": miles_left(c, odo), "odometer": odo}


def mark_done(db: Session, c: Chore, on: date | None = None) -> None:
    on = on or date.today()
    c.last_done = on
    c.next_due = next_after(on, c.every_n, c.every_unit)
    if c.vehicle_id:
        v = db.get(VaultEntry, c.vehicle_id)
        if v and v.odometer is not None:
            c.last_miles = v.odometer
    db.add(ChoreLog(chore_id=c.id, done_on=on))
    if c.item_id:
        item = db.get(Item, c.item_id)
        if item and item.quantity > 0:
            item.quantity -= 1
    db.commit()


def needs_buying(i: Item) -> bool:
    return i.on_list or (i.low_at is not None and i.quantity <= i.low_at)


def item_json(i: Item) -> dict:
    has_photo = i.photo_type is not None
    stamp = int(i.updated_at.timestamp()) if i.updated_at else 0
    return {"id": i.id, "name": i.name, "category": i.category, "quantity": float(i.quantity), "unit": i.unit,
            "low_at": float(i.low_at) if i.low_at is not None else None, "on_list": i.on_list, "notes": i.notes,
            "needs_buying": needs_buying(i), "photo_url": f"/api/items/{i.id}/photo?v={stamp}" if has_photo else None}


def adjust(db: Session, i: Item, delta: Decimal) -> None:
    i.quantity = max(Decimal("0"), i.quantity + delta)
    if delta > 0 and i.on_list and (i.low_at is None or i.quantity > i.low_at):
        i.on_list = False
    db.commit()


def set_photo(db: Session, i: Item, data: bytes, content_type: str) -> None:
    if not content_type.startswith("image/"):
        raise ValueError("That file isn't a picture")
    if len(data) > MAX_PHOTO:
        raise ValueError("That picture is too big (3 MB max)")
    i.photo, i.photo_type = data, content_type
    db.commit()


def get_photo(db: Session, item_id: int) -> tuple[bytes, str] | None:
    i = db.scalar(select(Item).options(undefer(Item.photo)).where(Item.id == item_id))
    if not i or not i.photo:
        return None
    return i.photo, i.photo_type or "image/jpeg"


def summary(db: Session) -> dict:
    today = date.today()
    chores = list(db.scalars(select(Chore)))
    items = list(db.scalars(select(Item)))
    odo = {v.id: v.odometer for v in db.scalars(select(VaultEntry))}
    statuses = [chore_status(c, today, odo.get(c.vehicle_id)) for c in chores]
    return {"overdue": statuses.count("overdue"), "due_soon": statuses.count("soon"),
            "shopping": sum(1 for i in items if needs_buying(i))}
