"""API routes for the house-assistant features."""
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import goals
from ..access import ensure_account, owner
from ..db import get_db
from ..models import Account, Goal
from .deps import _404, _day, auth

router = APIRouter()

class GoalBody(BaseModel):
    name: str | None = None
    target: Decimal | None = None
    target_date: str | None = None
    account_id: int | None = None
    saved: Decimal | None = None
    clear_account: bool = False


@router.get("/api/goals")
def list_goals(db: Session = Depends(get_db), _=auth):
    return goals.goals(db)

@router.post("/api/goals")
def create_goal(body: GoalBody, db: Session = Depends(get_db), _=auth):
    if not body.name or body.target is None:
        raise HTTPException(400, "Give the goal a name and an amount")
    if body.account_id:
        ensure_account(db.get(Account, body.account_id))
    g = Goal(name=body.name.strip(), target=body.target, target_date=_day(body.target_date),
             account_id=body.account_id, saved=body.saved or 0, owner_id=owner())
    db.add(g)
    db.commit()
    return {"id": g.id}

@router.patch("/api/goals/{gid}")
def patch_goal(gid: int, body: GoalBody, db: Session = Depends(get_db), _=auth):
    g = db.get(Goal, gid)
    if not g or g.owner_id != owner():
        _404()
    if body.account_id:
        ensure_account(db.get(Account, body.account_id))
    if body.name:
        g.name = body.name.strip()
    if body.target is not None:
        g.target = body.target
    if body.target_date is not None:
        g.target_date = _day(body.target_date)
    if body.saved is not None:
        g.saved = body.saved
    if body.clear_account:
        g.account_id = None
    elif body.account_id is not None:
        g.account_id = body.account_id
    db.commit()
    return {"ok": True}

@router.delete("/api/goals/{gid}")
def delete_goal(gid: int, db: Session = Depends(get_db), _=auth):
    g = db.get(Goal, gid)
    if not g or g.owner_id != owner():
        _404()
    db.delete(g)
    db.commit()
    return {"ok": True}
