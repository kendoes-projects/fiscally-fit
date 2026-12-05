import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import csv_import
from ..db import get_db
from .deps import current_user

log = logging.getLogger("finance")
router = APIRouter()

def _csv_text(body: dict) -> str:
    text = str(body.get("text") or "")
    if not text.strip():
        raise HTTPException(400, "Choose a CSV file")
    if len(text) > 12_000_000:
        raise HTTPException(413, "That file is over 12 MB")
    return text

@router.post("/api/csv/preview")
def csv_preview(body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    try:
        return csv_import.preview(db, _csv_text(body), str(body.get("filename") or ""), body.get("columns") or None,
                                  body.get("flip"), body.get("target") or None, body.get("accounts") or None,
                                  bool(body.get("include_ignored")))
    except ValueError as e:
        raise HTTPException(400, str(e))

@router.post("/api/csv/import")
def csv_run(body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    try:
        return csv_import.run_import(db, _csv_text(body), body.get("columns") or None, body.get("flip"), body.get("target") or None,
                                     body.get("categories") or {}, body.get("accounts") or {}, body.get("use_ai", True) is not False,
                                     bool(body.get("include_ignored")))
    except ValueError as e:
        raise HTTPException(400, str(e))
