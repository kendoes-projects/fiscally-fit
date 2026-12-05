"""API routes for the house-assistant features."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..db import get_db
from .deps import current_user

router = APIRouter()

@router.get("/api/scenarios")
def scenarios_list(db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import scenarios
    return {"saved": scenarios.saved(db), "baseline": scenarios.baseline(db)}

@router.post("/api/scenarios/run")
def scenarios_run(body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import scenarios
    try:
        return scenarios.run(db, body.get("items") or [], max(6, min(int(body.get("months") or 24), 60)), bool(body.get("rollover", True)))
    except ValueError as exc:
        raise HTTPException(400, str(exc))

@router.post("/api/scenarios")
def scenarios_save(body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import scenarios
    try:
        return {"saved": scenarios.save(db, str(body.get("name") or ""), body.get("items") or [], body.get("id"))}
    except ValueError as exc:
        raise HTTPException(400, str(exc))

@router.delete("/api/scenarios/{sid}")
def scenarios_delete(sid: int, db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import scenarios
    return {"saved": scenarios.delete(db, sid)}
