"""API routes for the house-assistant features."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import access
from ..db import get_db
from ..models import Category
from .deps import _404, auth

router = APIRouter()

class CatPatch(BaseModel):
    name: str | None = None
    color: str | None = None
    kind: str | None = None
    group: str | None = None


@router.patch("/api/categories/{cid}")
def patch_category(cid: int, body: CatPatch, db: Session = Depends(get_db), _=auth):
    c = db.get(Category, cid)
    if not access.can_see_category(c):
        _404()
    if body.name and body.name.strip():
        taken = db.scalar(select(Category).where(
            Category.book == c.book, Category.name == body.name.strip(), Category.id != c.id,
            Category.owner_id.is_(None) if c.owner_id is None else Category.owner_id == c.owner_id))
        if taken:
            raise HTTPException(400, "There's already a category with that name")
        c.name = body.name.strip()
    if body.color:
        c.color = body.color
    if body.kind in ("expense", "income", "transfer", "contribution"):
        c.kind = body.kind
    if body.group is not None:
        c.group_name = body.group.strip()[:40]  # "" = no group on purpose (startup only fills groups that were never set)
    try:
        db.commit()
    except Exception:  # noqa: BLE001
        db.rollback()
        raise HTTPException(400, "There's already a category with that name")
    return {"id": c.id, "book": c.book, "name": c.name, "kind": c.kind, "color": c.color, "group": c.group_name or None}

# ----- notifications -----
