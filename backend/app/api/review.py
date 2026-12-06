"""Routes for the Review inbox, weekly wrap-up and cash flow."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import review, settings_store, stats
from ..access import ensure_tx, has_house
from ..db import get_db
from ..notify import _raw
from .deps import auth, check_book, parse_day
from .serializers import tx_json


class IdsBody(BaseModel):
    book: str = "personal"
    ids: list[int] = []


class BookBody(BaseModel):
    book: str = "personal"
    anchor: str | None = None


class UndoBody(BaseModel):
    book: str = "personal"
    ids: list[int] = []
    week: str | None = None   # the finished week to bring back, if the action was "Finish week"

router = APIRouter()


def item(t):
    return {**tx_json(t), "reviewed": t.reviewed is not False, "cat_source": t.cat_source,
            "cat_confidence": float(t.cat_confidence) if t.cat_confidence is not None else None,
            "shaky": review._priority(t) < 2}


@router.get("/api/review")
def get_review(book: str, anchor: str | None = None, db: Session = Depends(get_db), _=auth):
    check_book(book)
    today = parse_day(anchor)
    rows = review.waiting(db, book)
    start, _end = review.week_bounds(today)
    show_wrap = today.weekday() >= int(_raw(db, "wrap_day") or 6) or anchor is not None
    if anchor is None and settings_store.get(db, f"wrap_done_{book}") == start.isoformat():
        show_wrap = False  # this week was already finished
    wrap = review.week_wrap(db, book, today, float(_raw(db, "large_charge") or 250)) if show_wrap else None
    return {"items": [item(t) for t in rows[:300]], "count": len(rows), "wrap": wrap}

@router.get("/api/review/counts")
def review_counts(db: Session = Depends(get_db), _=auth):
    return {"personal": review.count(db, "personal"), "house": review.count(db, "house") if has_house() else 0}

@router.get("/api/review/wrap")
def get_wrap(book: str, anchor: str | None = None, db: Session = Depends(get_db), _=auth):
    check_book(book)
    return review.week_wrap(db, book, parse_day(anchor), float(_raw(db, "large_charge") or 250))

@router.post("/api/review/accept")
def accept(body: IdsBody, db: Session = Depends(get_db), _=auth):
    check_book(body.book)
    ids = review.accept(db, body.book, body.ids)
    return {"reviewed": len(ids), "ids": ids}

@router.post("/api/review/all")
def accept_all(body: BookBody, db: Session = Depends(get_db), _=auth):
    check_book(body.book)
    ids = review.mark_all(db, body.book)
    return {"reviewed": len(ids), "ids": ids}

@router.post("/api/review/finish-week")
def finish_week(body: BookBody, db: Session = Depends(get_db), _=auth):
    check_book(body.book)
    start, end = review.week_bounds(parse_day(body.anchor))
    ids = review.mark_all(db, body.book, None, end)
    settings_store.put(db, f"wrap_done_{body.book}", start.isoformat())
    db.commit()
    return {"reviewed": len(ids), "ids": ids, "week": start.isoformat()}

@router.post("/api/review/undo")
def undo_review(body: UndoBody, db: Session = Depends(get_db), _=auth):
    """Undo the last Review action: the transactions go back to the inbox (and a finished week comes back)."""
    check_book(body.book)
    n = review.unaccept(db, body.book, body.ids)
    if body.week and settings_store.get(db, f"wrap_done_{body.book}") == body.week:
        settings_store.put(db, f"wrap_done_{body.book}", None)
        db.commit()
    return {"restored": n}

@router.post("/api/review/apply-payee/{tid}")
def apply_payee(tid: int, db: Session = Depends(get_db), _=auth):
    from ..models import Transaction
    t = ensure_tx(db.get(Transaction, tid))
    if t.category_id is None:
        raise HTTPException(400, "Pick a category first")
    return {"updated": review.apply_payee(db, t)}

@router.get("/api/cashflow")
def cashflow(book: str, period: str = "month", anchor: str | None = None, db: Session = Depends(get_db), _=auth):
    check_book(book)
    if period not in ("week", "month", "year"):
        raise HTTPException(400, "period must be week, month or year")
    start, end = stats.period_bounds(period, parse_day(anchor))
    return review.cashflow(db, book, start, end)
