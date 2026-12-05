import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .. import access, grid
from ..access import category_clause
from ..db import get_db
from ..models import CATEGORY_KINDS, Category, Transaction
from .deps import _404, check_book, current_user
from .schemas import CategoryBody
from .serializers import category_json

log = logging.getLogger("finance")
router = APIRouter()

@router.get("/api/categories")
def list_categories(book: str, db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(book)
    return [category_json(c) for c in db.scalars(select(Category).where(category_clause(Category, book)).order_by(Category.kind, Category.name))]

@router.post("/api/categories")
def create_category(body: CategoryBody, db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(body.book)
    if body.kind not in CATEGORY_KINDS:
        raise HTTPException(400, "Unknown category kind")
    owner = access.owner() if body.book == "personal" else None
    dup = db.scalar(select(Category).where(Category.book == body.book, Category.name == body.name.strip(),
                                           Category.owner_id.is_(None) if owner is None else Category.owner_id == owner))
    if dup:
        raise HTTPException(400, "There's already a category with that name")
    from ..seed import default_group
    c = Category(book=body.book, owner_id=owner, name=body.name.strip(), kind=body.kind, color=body.color,
                 group_name=default_group(body.name.strip(), body.kind))
    db.add(c)
    db.commit()
    return category_json(c)

@router.delete("/api/categories/{cid}")
def delete_category(cid: int, db: Session = Depends(get_db), _=Depends(current_user)):
    c = db.get(Category, cid)
    if not access.can_see_category(c):
        _404()
    db.delete(c)
    db.commit()
    return {"ok": True}

# transactions
@router.put("/api/categories/{cid}/early-days")
def set_early_days(cid: int, body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    """Payments on the 1st..N in this category count for the month before (0 / empty = off)."""
    c = db.get(Category, cid)
    if not access.can_see_category(c):
        raise HTTPException(404, "Unknown category")
    n = int(body.get("days") or 0)
    c.early_days = max(1, min(n, 15)) if n else None
    db.commit()
    ledger = grid.ledger_account(db)
    adj = db.scalars(select(Transaction).where(Transaction.account_id == ledger.id, Transaction.source == "grid",
                                               Transaction.category_id == cid,
                                               Transaction.description == "Spreadsheet adjustment")).all()
    return {"category_id": cid, "early_days": c.early_days, "adjustments": len(adj),
            "adjustment_months": sorted({t.posted.strftime("%b %Y") for t in adj})}

@router.post("/api/categories/{cid}/clear-adjustments")
def clear_adjustments(cid: int, db: Session = Depends(get_db), _=Depends(current_user)):
    """Remove the typed-in 'Spreadsheet adjustment' rows in a category (the ones that evened out double months)."""
    c = db.get(Category, cid)
    if not access.can_see_category(c):
        raise HTTPException(404, "Unknown category")
    ledger = grid.ledger_account(db)
    n = db.execute(delete(Transaction).where(Transaction.account_id == ledger.id, Transaction.source == "grid",
                                             Transaction.category_id == cid,
                                             Transaction.description == "Spreadsheet adjustment")).rowcount
    db.commit()
    return {"removed": n}
