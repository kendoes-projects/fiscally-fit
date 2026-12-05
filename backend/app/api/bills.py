"""API routes for the house-assistant features."""
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import access, recurring
from ..access import owner
from ..db import get_db
from ..models import Bill, RecurringOverride
from .deps import _404, _day, auth, check_book

router = APIRouter()

class LabelBody(BaseModel):
    key: str
    label: str | None = None
    name: str | None = None


class BillBody(BaseModel):
    name: str
    amount: Decimal
    book: str = "house"
    day_of_month: int = 1
    every_months: int = 1
    start_month: str | None = None
    is_subscription: bool = False


@router.get("/api/recurring")
def get_recurring(book: str | None = None, db: Session = Depends(get_db), _=auth):
    if book:
        check_book(book)
    return recurring.detect(db, book)

@router.get("/api/recurring/calendar")
def get_calendar(year: int, month: int, book: str | None = None, db: Session = Depends(get_db), _=auth):
    return recurring.calendar(db, year, month, book)

@router.put("/api/recurring/label")
def label_recurring(body: LabelBody, db: Session = Depends(get_db), _=auth):
    if body.key.startswith("personal:") and not body.key.startswith(f"personal:{owner()}|"):
        _404()
    if body.key.startswith(("house|", "bill:")) and not access.has_house():
        _404()
    o = db.scalar(select(RecurringOverride).where(RecurringOverride.key == body.key))
    if not o:
        o = RecurringOverride(key=body.key, owner_id=owner())
        db.add(o)
    if body.label is not None:
        o.label = body.label if body.label in ("bill", "subscription", "ignore") else None
    if body.name is not None:
        o.name = body.name.strip() or None
    db.commit()
    return {"ok": True}

@router.post("/api/bills")
def create_bill(body: BillBody, db: Session = Depends(get_db), _=auth):
    check_book(body.book)
    b = Bill(name=body.name.strip(), amount=body.amount, book=body.book, owner_id=owner() if body.book == "personal" else None, day_of_month=max(1, min(31, body.day_of_month)),
             every_months=max(1, body.every_months), start_month=_day(body.start_month),
             is_subscription=body.is_subscription)
    db.add(b)
    db.commit()
    return {"id": b.id}

@router.delete("/api/bills/{bid}")
def delete_bill(bid: int, db: Session = Depends(get_db), _=auth):
    b = db.get(Bill, bid) or _404()
    if (b.book == "house" and not access.has_house()) or (b.book == "personal" and b.owner_id != owner()):
        _404()
    db.delete(b)
    db.commit()
    return {"ok": True}

# ----- home info vault -----
