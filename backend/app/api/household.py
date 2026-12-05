import logging
from datetime import date

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import access, home
from ..db import get_db
from ..models import Chore, ChoreLog, Item
from .deps import _404, current_user, house_user, parse_day
from .schemas import AdjustBody, ChoreBody, DoneBody, ItemBody

log = logging.getLogger("finance")
router = APIRouter()

def chore_out(db, c):
    return home.chore_json(c, None, db)

@router.get("/api/chores")
def list_chores(db: Session = Depends(get_db), _=Depends(house_user)):
    return [chore_out(db, c) for c in db.scalars(select(Chore).order_by(Chore.next_due, Chore.name))]

@router.post("/api/chores")
def create_chore(body: ChoreBody, db: Session = Depends(get_db), _=Depends(house_user)):
    if not body.name or not body.name.strip():
        raise HTTPException(400, "Give it a name")
    unit = body.every_unit or "months"
    if unit not in home.UNITS or (body.every_n or 1) < 1:
        raise HTTPException(400, "Pick how often")
    n = body.every_n or 1
    last = parse_day(body.last_done) if body.last_done else None
    due = parse_day(body.next_due) if body.next_due else (home.next_after(last, n, unit) if last else date.today())
    c = Chore(name=body.name.strip(), notes=body.notes, every_n=n, every_unit=unit, last_done=last, next_due=due,
              item_id=body.item_id, vehicle_id=body.vehicle_id, every_miles=body.every_miles, last_miles=body.last_miles)
    db.add(c)
    db.commit()
    return chore_out(db, c)

@router.patch("/api/chores/{cid}")
def patch_chore(cid: int, body: ChoreBody, db: Session = Depends(get_db), _=Depends(house_user)):
    c = db.get(Chore, cid) or _404()
    if body.name is not None:
        c.name = body.name.strip()
    if body.notes is not None:
        c.notes = body.notes
    if body.every_unit is not None:
        if body.every_unit not in home.UNITS:
            raise HTTPException(400, "Pick how often")
        c.every_unit = body.every_unit
    if body.every_n is not None:
        c.every_n = max(1, body.every_n)
    if body.next_due is not None:
        c.next_due = parse_day(body.next_due)
    elif (body.every_n is not None or body.every_unit is not None) and c.last_done:
        c.next_due = home.next_after(c.last_done, c.every_n, c.every_unit)
    if body.clear_item:
        c.item_id = None
    elif body.item_id is not None:
        c.item_id = body.item_id
    if body.clear_vehicle:
        c.vehicle_id = c.every_miles = c.last_miles = None
    else:
        for f in ("vehicle_id", "every_miles", "last_miles"):
            if getattr(body, f) is not None:
                setattr(c, f, getattr(body, f))
    db.commit()
    return chore_out(db, c)

@router.post("/api/chores/{cid}/done")
def chore_done(cid: int, body: DoneBody, db: Session = Depends(get_db), _=Depends(house_user)):
    c = db.get(Chore, cid) or _404()
    home.mark_done(db, c, parse_day(body.date) if body.date else None)
    return chore_out(db, c)

@router.get("/api/chores/{cid}/history")
def chore_history(cid: int, db: Session = Depends(get_db), _=Depends(house_user)):
    rows = db.scalars(select(ChoreLog).where(ChoreLog.chore_id == cid).order_by(ChoreLog.done_on.desc()).limit(50))
    return [r.done_on.isoformat() for r in rows]

@router.delete("/api/chores/{cid}")
def delete_chore(cid: int, db: Session = Depends(get_db), _=Depends(house_user)):
    c = db.get(Chore, cid) or _404()
    db.delete(c)
    db.commit()
    return {"ok": True}

# household: supplies
@router.get("/api/items")
def list_items(db: Session = Depends(get_db), _=Depends(house_user)):
    return [home.item_json(i) for i in db.scalars(select(Item).order_by(Item.category, Item.name))]

@router.post("/api/items")
def create_item(body: ItemBody, db: Session = Depends(get_db), _=Depends(house_user)):
    if not body.name or not body.name.strip():
        raise HTTPException(400, "Give it a name")
    i = Item(name=body.name.strip(), category=(body.category or "Household").strip(), quantity=body.quantity or 0,
             unit=body.unit, low_at=body.low_at, on_list=bool(body.on_list), notes=body.notes)
    db.add(i)
    db.commit()
    return home.item_json(i)

@router.patch("/api/items/{iid}")
def patch_item(iid: int, body: ItemBody, db: Session = Depends(get_db), _=Depends(house_user)):
    i = db.get(Item, iid) or _404()
    for field in ("name", "category", "quantity", "unit", "low_at", "on_list", "notes"):
        val = getattr(body, field)
        if val is not None:
            setattr(i, field, val.strip() if isinstance(val, str) and field in ("name", "category") else val)
    if body.clear_low_at:
        i.low_at = None
    db.commit()
    return home.item_json(i)

@router.post("/api/items/{iid}/adjust")
def adjust_item(iid: int, body: AdjustBody, db: Session = Depends(get_db), _=Depends(house_user)):
    i = db.get(Item, iid) or _404()
    home.adjust(db, i, body.delta)
    return home.item_json(i)

@router.put("/api/items/{iid}/photo")
async def upload_photo(iid: int, file: UploadFile = File(...), db: Session = Depends(get_db), _=Depends(house_user)):
    i = db.get(Item, iid) or _404()
    try:
        home.set_photo(db, i, await file.read(), file.content_type or "")
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return home.item_json(i)

@router.delete("/api/items/{iid}/photo")
def delete_photo(iid: int, db: Session = Depends(get_db), _=Depends(house_user)):
    i = db.get(Item, iid) or _404()
    i.photo, i.photo_type = None, None
    db.commit()
    return home.item_json(i)

@router.get("/api/items/{iid}/photo")
def get_photo(iid: int, db: Session = Depends(get_db), _=Depends(house_user)):
    found = home.get_photo(db, iid)
    if not found:
        _404()
    data, ctype = found
    return Response(data, media_type=ctype, headers={"Cache-Control": "private, max-age=31536000"})

@router.delete("/api/items/{iid}")
def delete_item(iid: int, db: Session = Depends(get_db), _=Depends(house_user)):
    i = db.get(Item, iid) or _404()
    db.delete(i)
    db.commit()
    return {"ok": True}

@router.get("/api/home/summary")
def home_summary(db: Session = Depends(get_db), _=Depends(current_user)):
    if not access.has_house():
        return {"overdue": 0, "due_soon": 0, "shopping": 0}
    return home.summary(db)

# rules
