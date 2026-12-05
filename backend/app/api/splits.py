"""API routes for the house-assistant features."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Transaction
from .deps import current_user

router = APIRouter()

@router.get("/api/transactions/{tid}/split")
def split_get(tid: int, db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import splits
    t = _own_tx(db, tid)
    return {"parts": [tx_json_light(p) for p in splits.parts(db, t)], "from_receipt": splits.from_receipt(db, t),
            "amount": float(t.amount), "has_parts": bool(t.has_parts)}

@router.put("/api/transactions/{tid}/split")
def split_put(tid: int, body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import splits
    t = _own_tx(db, tid)
    try:
        ps = splits.split(db, t, body.get("lines") or [])
    except (ValueError, ArithmeticError) as exc:
        db.rollback()
        raise HTTPException(400, str(exc))
    return {"parts": [tx_json_light(p) for p in ps], "has_parts": True}

@router.delete("/api/transactions/{tid}/split")
def split_delete(tid: int, db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import splits
    splits.unsplit(db, _own_tx(db, tid))
    return {"has_parts": False}

def _own_tx(db: Session, tid: int) -> Transaction:
    from ..access import can_see_account
    t = db.get(Transaction, tid)
    if t is None or t.account is None or not can_see_account(t.account):
        raise HTTPException(404, "Unknown transaction")
    return t

def tx_json_light(t: Transaction) -> dict:
    return {"id": t.id, "amount": float(t.amount), "category_id": t.category_id,
            "category": t.category.name if t.category else None, "note": t.notes}
