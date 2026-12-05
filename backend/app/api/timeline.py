"""API routes for the house-assistant features."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_db
from .deps import current_user

router = APIRouter()

@router.get("/api/timeline")
def money_timeline(db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import timeline
    return timeline.build(db)
