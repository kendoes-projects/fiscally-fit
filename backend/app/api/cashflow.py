import logging

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import settings_store
from ..db import get_db
from .deps import check_book, current_user

log = logging.getLogger("finance")
router = APIRouter()

@router.get("/api/calendar")
def cash_calendar(book: str = "personal", account_id: int | None = None, db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(book)
    from .. import cashcal
    return cashcal.build(db, book, account_id)

@router.put("/api/calendar/threshold")
def cash_threshold(body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    v = max(0.0, float(body.get("amount") or 0))
    from .. import cashcal
    book = body.get("book") or "personal"
    check_book(book)
    settings_store.put(db, cashcal.threshold_key(book), f"{v:.2f}")
    if "notify" in body:
        settings_store.put(db, "notify_lowbal", "true" if body["notify"] else "false")
    db.commit()
    return {"threshold": v}
