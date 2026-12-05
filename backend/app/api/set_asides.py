import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..db import get_db
from .deps import check_book, current_user

log = logging.getLogger("finance")
router = APIRouter()

@router.get("/api/set-asides")
def set_asides_list(book: str = "personal", db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(book)
    from .. import set_asides
    return set_asides.listing(db, book)

@router.post("/api/set-asides")
def set_asides_add(body: dict, book: str = "personal", db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(book)
    from .. import set_asides
    set_asides.save(db, body, book)
    return set_asides.listing(db, book)

@router.put("/api/set-asides/{sid}")
def set_asides_edit(sid: int, body: dict, book: str = "personal", db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import set_asides
    try:
        set_asides.save(db, body, book, sid)
    except ValueError as e:
        raise HTTPException(404, str(e))
    return set_asides.listing(db, book)

@router.delete("/api/set-asides/{sid}")
def set_asides_delete(sid: int, book: str = "personal", db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import set_asides
    try:
        set_asides.delete(db, sid)
    except ValueError as e:
        raise HTTPException(404, str(e))
    return set_asides.listing(db, book)
