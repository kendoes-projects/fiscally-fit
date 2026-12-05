"""API routes for the house-assistant features."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_db
from .deps import check_book, current_user

router = APIRouter()

@router.get("/api/anomalies")
def anomalies_list(book: str = "personal", all: bool = False, db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(book)
    from .. import anomalies
    return {"items": anomalies.find(db, book, include_ok=all)}

@router.post("/api/anomalies/dismiss")
def anomalies_dismiss(body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import anomalies
    anomalies.dismiss(db, str(body.get("id") or ""), undo=bool(body.get("undo")))
    return {"ok": True}
