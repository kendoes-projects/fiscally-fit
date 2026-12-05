import json
import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import access, duplicates, settings_store
from ..access import ensure_tx
from ..db import get_db
from ..models import BOOKS, Transaction
from .deps import check_book, current_user
from .schemas import DupBody
from .serializers import tx_json

log = logging.getLogger("finance")
router = APIRouter()

@router.get("/api/duplicates")
def get_duplicates(book: str, db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(book)
    return duplicates.find_duplicates(db, book)

@router.get("/api/duplicates/count")
def count_duplicates(db: Session = Depends(get_db), _=Depends(current_user)):
    return {b: (sum(1 for d in duplicates.find_duplicates(db, b) if d["confidence"] == "likely")
                if (b == "personal" or access.has_house()) else 0) for b in BOOKS}

@router.post("/api/duplicates/hide")
def hide_duplicate(body: DupBody, db: Session = Depends(get_db), _=Depends(current_user)):
    ensure_tx(db.get(Transaction, body.hide_id or 0))
    ensure_tx(db.get(Transaction, body.keep_id or 0))
    try:
        duplicates.mark_duplicate(db, body.hide_id, body.keep_id)
    except (ValueError, TypeError) as exc:
        raise HTTPException(400, str(exc))
    return {"ok": True}

@router.post("/api/duplicates/keep-both")
def keep_both(body: DupBody, db: Session = Depends(get_db), _=Depends(current_user)):
    if not body.a or not body.b:
        raise HTTPException(400, "Need both transactions")
    ensure_tx(db.get(Transaction, body.a))
    ensure_tx(db.get(Transaction, body.b))
    duplicates.keep_both(db, body.a, body.b)
    return {"ok": True}

@router.get("/api/duplicates/hidden")
def hidden_duplicates(book: str, db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(book)
    return [tx_json(t) for t in duplicates.hidden(db, book)]

@router.get("/api/duplicates/csv-cleanup")
def csv_cleanup_preview(book: str = "personal", db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(book)
    r = duplicates.csv_cleanup(db, book)
    last = json.loads(settings_store.get(db, "csv_cleanup_last") or "[]")
    return {"count": r["count"], "examples": r["examples"], "can_undo": len(last)}

@router.post("/api/duplicates/csv-cleanup")
def csv_cleanup_run(book: str = "personal", db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(book)
    r = duplicates.csv_cleanup(db, book, apply=True)
    settings_store.put(db, "csv_cleanup_last", json.dumps(r["hidden_ids"]))
    db.commit()
    return {"hidden": r["count"]}

@router.post("/api/duplicates/csv-cleanup/undo")
def csv_cleanup_undo(db: Session = Depends(get_db), _=Depends(current_user)):
    ids = json.loads(settings_store.get(db, "csv_cleanup_last") or "[]")
    n = duplicates.undo_cleanup(db, ids)
    settings_store.put(db, "csv_cleanup_last", "[]")
    db.commit()
    return {"restored": n}
