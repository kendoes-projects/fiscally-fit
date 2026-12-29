import logging

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from .. import access, grid, house, importer
from ..db import get_db
from .deps import ai_call, current_user, house_user, parse_day
from .schemas import CellBody

log = logging.getLogger("finance")
router = APIRouter()

@router.get("/api/house/month")
def house_month(year: int, month: int, db: Session = Depends(get_db), _=Depends(house_user)):
    return house.month_summary(db, year, month)

@router.get("/api/house/year")
def house_year(year: int, db: Session = Depends(get_db), _=Depends(house_user)):
    return house.year_table(db, year)

@router.get("/api/house/grid")
def house_grid(year: int, db: Session = Depends(get_db), _=Depends(house_user)):
    return grid.get_grid(db, year)

@router.get("/api/house/grid/cell")
def house_grid_cell_detail(year: int, month: int, key: str | None = None, kind: str | None = None,
                           db: Session = Depends(get_db), _=Depends(house_user)):
    if not 1 <= month <= 12:
        raise HTTPException(400, "Bad month")
    if (key is None) == (kind is None) or kind not in (None, "bill", "contribution"):
        raise HTTPException(400, "Give either a row key or a kind")
    return grid.cell_transactions(db, year, month, key=key, kind=kind)

@router.put("/api/house/grid/cell")
def house_grid_cell(body: CellBody, db: Session = Depends(get_db), _=Depends(house_user)):
    if not 1 <= body.month <= 12:
        raise HTTPException(400, "Bad month")
    try:
        grid.set_cell(db, body.year, body.month, body.category_id, body.split, body.contributor, body.amount)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return grid.get_grid(db, body.year)

@router.put("/api/house/grid/lock")
def house_grid_lock(body: CellBody, db: Session = Depends(get_db), _=Depends(house_user)):
    if not 1 <= body.month <= 12:
        raise HTTPException(400, "Bad month")
    try:
        grid.lock_cell(db, body.year, body.month, body.category_id, body.split, body.contributor, body.locked)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return grid.get_grid(db, body.year)

@router.get("/api/house/sheet-check")
def sheet_check_get(year: int, all: bool = False, db: Session = Depends(get_db), _=Depends(house_user)):
    from .. import sheet_check
    return sheet_check.check(db, year, include_ok=all)

@router.post("/api/transfers/scan")
def transfers_scan(db: Session = Depends(get_db), _=Depends(current_user)):
    """Find card payments and transfers between your accounts and file them as Transfers (not spending)."""
    from .. import transfers
    return transfers.detect(db, owner_id=access.OWNER.get())

@router.post("/api/house/sheet-check/fix")
def sheet_check_fix(body: dict, db: Session = Depends(get_db), _=Depends(house_user)):
    from .. import sheet_check
    try:
        return {"message": sheet_check.apply(db, body)}
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(400, str(exc) or "Couldn't apply that")

@router.post("/api/house/sheet-check/dismiss")
def sheet_check_dismiss(body: dict, db: Session = Depends(get_db), _=Depends(house_user)):
    from .. import sheet_check
    sheet_check.dismiss(db, str(body.get("id") or ""), undo=bool(body.get("undo")))
    return {"ok": True}

@router.post("/api/house/sheet-check/ai")
def sheet_check_ai(year: int, db: Session = Depends(get_db), _=Depends(house_user)):
    from .. import sheet_check
    return ai_call(lambda: sheet_check.ask_model(db, year))

@router.post("/api/house/import")
async def house_import(file: UploadFile = File(...), start_year: int = Form(...), start_month: int = Form(...),
                       through: str | None = Form(None), commit: bool = Form(False),
                       db: Session = Depends(get_db), _=Depends(house_user)):
    content = (await file.read()).decode("utf-8-sig", errors="replace")
    through_d = parse_day(through + "-01" if through and len(through) == 7 else through) if through else None
    try:
        parsed = importer.parse(content, start_year, start_month, through_d)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    result = {"months": parsed["months"], "skipped": parsed["skipped"],
              "excluded_future_months": parsed["excluded_future_months"], "entries": len(parsed["entries"])}
    if commit:
        result["imported"] = importer.commit(db, parsed)
    return result
