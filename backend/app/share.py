"""A private link for the person you share the household with: House-only view of bills, shares, the shopping list and upkeep. No personal data."""
import secrets
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from .home import chore_json, item_json, needs_buying
from .house import month_summary, people
from .models import Chore, Item, ShareLink
from .stats import add_months


def create(db: Session, label: str, can_edit: bool) -> ShareLink:
    link = ShareLink(token=secrets.token_urlsafe(24), label=label.strip() or "Shared", can_edit=can_edit)
    db.add(link)
    db.commit()
    return link


def find(db: Session, token: str) -> ShareLink | None:
    if not token or len(token) < 20:
        return None
    return db.scalar(select(ShareLink).where(ShareLink.token == token))


def view(db: Session, link: ShareLink, year: int | None = None, month: int | None = None) -> dict:
    today = date.today()
    y, m = (year or today.year), (month or today.month)
    cur = month_summary(db, y, m)
    prev_d = add_months(date(y, m, 1), -1)
    prev = month_summary(db, prev_d.year, prev_d.month)
    items = [item_json(i) for i in db.scalars(select(Item).order_by(Item.category, Item.name))]
    for it in items:
        if it["photo_url"]:
            it["photo_url"] = it["photo_url"].replace("/api/items/", f"/api/share/{link.token}/items/")
    chores = sorted((chore_json(c, None, db) for c in db.scalars(select(Chore))), key=lambda c: c["next_due"])
    return {"label": link.label, "can_edit": link.can_edit, "people": people(), "year": y, "month": m,
            "this_month": {k: cur[k] for k in ("total", "share", "contributed", "owed", "bills")},
            "last_month": {"year": prev_d.year, "month": prev_d.month,
                           **{k: prev[k] for k in ("total", "share", "contributed", "owed")}},
            "shopping": [i for i in items if i["needs_buying"]], "items": items, "chores": chores}


def add_to_list(db: Session, name: str) -> None:
    name = name.strip()
    if not name:
        raise ValueError("Type what's needed")
    existing = db.scalar(select(Item).where(Item.name.ilike(name)))
    if existing:
        existing.on_list = True
    else:
        db.add(Item(name=name, category="Groceries", on_list=True))
    db.commit()


__all__ = ["create", "find", "view", "add_to_list", "needs_buying"]
