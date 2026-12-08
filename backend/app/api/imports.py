import logging
from datetime import date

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

@router.post("/api/csv/check")
def csv_check(body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    """Compare the file with what's already here before importing: row by row and month by month.
    With "download": "rows" or "months" it returns that table as a CSV file."""
    from fastapi.responses import Response
    try:
        report = csv_import.check(db, _csv_text(body), str(body.get("filename") or ""), body.get("columns") or None,
                                  body.get("flip"), body.get("target") or None, body.get("accounts") or None,
                                  bool(body.get("include_ignored")))
    except ValueError as e:
        raise HTTPException(400, str(e))
    kind = body.get("download")
    if kind in ("rows", "months"):
        name = "import-check-by-row.csv" if kind == "rows" else "import-check-by-month.csv"
        return Response(csv_import.check_csv(report, kind), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="{name}"'})
    return {"summary": report["summary"], "months": report["months"]}

@router.post("/api/csv/import")
def csv_run(body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    try:
        return csv_import.run_import(db, _csv_text(body), body.get("columns") or None, body.get("flip"), body.get("target") or None,
                                     body.get("categories") or {}, body.get("accounts") or {}, body.get("use_ai", True) is not False,
                                     bool(body.get("include_ignored")))
    except ValueError as e:
        raise HTTPException(400, str(e))


def _day(v) -> date | None:
    try:
        return date.fromisoformat(v) if v else None
    except ValueError:
        raise HTTPException(400, "Use dates like 2024-01-31")

@router.get("/api/csv/history")
def csv_history(book: str = "personal", db: Session = Depends(get_db), _=Depends(current_user)):
    """What CSV imports have brought in, per account (to erase and import again)."""
    from .. import erase
    from .deps import check_book
    check_book(book)
    return {"accounts": erase.csv_summary(db, book)}

@router.post("/api/csv/erase")
def csv_erase(body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    """Erase CSV-imported transactions. Without "confirm": true it only counts what would go."""
    from .. import erase
    from .deps import check_book
    book = body.get("book") or "personal"
    check_book(book)
    return erase.erase_csv(db, book, body.get("account_id") or None, _day(body.get("start")), _day(body.get("end")),
                           apply=body.get("confirm") is True)


@router.get("/api/me/history")
def my_history(db: Session = Depends(get_db), _=Depends(current_user)):
    """How much history your Personal side holds (for Settings → Start fresh)."""
    from .. import erase
    return erase.personal_summary(db)

@router.post("/api/me/history/erase")
def erase_my_history(body: dict, db: Session = Depends(get_db), user=Depends(current_user)):
    """Erase your whole Personal history. Needs {"confirm": "ERASE"} and your password."""
    from .. import erase
    from ..security import verify_password
    if body.get("confirm") != "ERASE":
        raise HTTPException(400, 'Type ERASE to confirm')
    if not verify_password(str(body.get("password") or ""), user.password_hash):
        raise HTTPException(403, "That password isn't right")
    return erase.erase_personal(db, user.id, bool(body.get("remove_accounts")), bool(body.get("receipts")),
                                body.get("redownload", True) is not False)
