"""API routes for the house-assistant features."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Transaction
from .deps import current_user

router = APIRouter()

@router.get("/api/assets")
def assets_list(db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import assets
    return {"assets": [assets.to_json(db, a) for a in assets.mine(db)], "kinds": assets.KINDS,
            "suggestions": assets.suggestions(db)}

@router.post("/api/assets")
def assets_add(body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import assets
    try:
        return assets.to_json(db, assets.save(db, None, body))
    except (ValueError, ArithmeticError) as exc:
        db.rollback()
        raise HTTPException(400, str(exc) or "Check the dates and amounts")

@router.put("/api/assets/{aid}")
def assets_edit(aid: int, body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import assets
    a = assets.get(db, aid)
    if a is None:
        raise HTTPException(404, "Unknown asset")
    try:
        return assets.to_json(db, assets.save(db, a, body))
    except (ValueError, ArithmeticError) as exc:
        db.rollback()
        raise HTTPException(400, str(exc) or "Check the dates and amounts")

@router.delete("/api/assets/{aid}")
def assets_delete(aid: int, db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import assets
    a = assets.get(db, aid)
    if a is None:
        raise HTTPException(404, "Unknown asset")
    for t in db.scalars(select(Transaction).where(Transaction.asset_id == aid)):
        t.asset_id = None
    db.delete(a)
    db.commit()
    return {"ok": True}

@router.post("/api/assets/{aid}/costs")
def assets_link(aid: int, body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import assets
    a = assets.get(db, aid)
    if a is None:
        raise HTTPException(404, "Unknown asset")
    assets.link(db, a, body.get("ids") or [], bool(body.get("on", True)))
    return assets.to_json(db, a)
