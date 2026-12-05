import logging
from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import ai
from ..db import get_db
from .deps import ai_call, check_book, current_user

log = logging.getLogger("finance")
router = APIRouter()

@router.get("/api/full-review")
def full_review_get(book: str = "personal", db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(book)
    from .. import full_review
    d = full_review.digest(db, None, date.today(), book)
    cloud = ai.cloud_settings(db)
    return {"report": full_review.last(db, book), "cloud": cloud["ready"], "model": cloud["model"],
            "stats": {k: d.get(k) for k in ("count", "start", "months", "uncategorized", "sources", "mixed_payees")}}

@router.post("/api/full-review")
def full_review_run(body: dict, book: str = "personal", db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(book)
    from .. import full_review
    m = body.get("months")
    return ai_call(lambda: full_review.run(db, int(m) if m else None, book))

@router.get("/api/full-review/fix/{i}/transactions")
def full_review_fix_rows(i: int, book: str = "personal", db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(book)
    from .. import full_review
    return ai_call(lambda: full_review.fix_rows(db, i, book))

@router.post("/api/full-review/fix/{i}")
def full_review_fix(i: int, body: dict | None = None, book: str = "personal", db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(book)
    from .. import full_review
    only = (body or {}).get("ids")
    return ai_call(lambda: full_review.apply_fix(db, i, [int(x) for x in only] if only is not None else None, book))

@router.post("/api/full-review/fix/{i}/rule")
def full_review_rule(i: int, book: str = "personal", db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(book)
    from .. import full_review
    return ai_call(lambda: full_review.make_rule(db, i, book))

@router.post("/api/full-review/fix/{i}/undo")
def full_review_undo(i: int, book: str = "personal", db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(book)
    from .. import full_review
    return ai_call(lambda: full_review.undo_fix(db, i, book))
