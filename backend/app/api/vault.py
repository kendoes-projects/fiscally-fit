"""API routes for the house-assistant features."""
from datetime import date

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session, undefer

from ..db import get_db
from ..models import Chore, VaultEntry, VaultFile
from .deps import _404, _day, house_auth

router = APIRouter()

MAX_FILE = 15 * 1024 * 1024
VAULT_KINDS = ("Appliance", "Warranty", "Document", "Vehicle", "Lease", "Insurance", "Other")


class VaultBody(BaseModel):
    kind: str | None = None
    name: str | None = None
    brand: str | None = None
    model: str | None = None
    serial: str | None = None
    purchased_on: str | None = None
    expires_on: str | None = None
    remind_days: int | None = None
    odometer: int | None = None
    notes: str | None = None


def vault_json(v: VaultEntry, db: Session) -> dict:
    files = db.scalars(select(VaultFile).where(VaultFile.entry_id == v.id).order_by(VaultFile.id))
    days = (v.expires_on - date.today()).days if v.expires_on else None
    return {"id": v.id, "kind": v.kind, "name": v.name, "brand": v.brand, "model": v.model, "serial": v.serial,
            "purchased_on": v.purchased_on.isoformat() if v.purchased_on else None,
            "expires_on": v.expires_on.isoformat() if v.expires_on else None, "days_left": days,
            "expiring": days is not None and 0 <= days <= (v.remind_days or 30), "expired": days is not None and days < 0,
            "remind_days": v.remind_days, "odometer": v.odometer,
            "odometer_date": v.odometer_date.isoformat() if v.odometer_date else None, "notes": v.notes,
            "files": [{"id": f.id, "filename": f.filename, "content_type": f.content_type, "size": f.size,
                       "url": f"/api/vault/files/{f.id}"} for f in files]}

def apply_vault(v: VaultEntry, body: VaultBody):
    if body.kind is not None:
        v.kind = body.kind if body.kind in VAULT_KINDS else "Other"
    for f in ("name", "brand", "model", "serial", "notes"):
        val = getattr(body, f)
        if val is not None:
            setattr(v, f, val.strip() or None if f != "name" else val.strip())
    if body.purchased_on is not None:
        v.purchased_on = _day(body.purchased_on)
    if body.expires_on is not None:
        v.expires_on = _day(body.expires_on)
    if body.remind_days is not None:
        v.remind_days = body.remind_days
    if body.odometer is not None and body.odometer != v.odometer:
        v.odometer, v.odometer_date = body.odometer, date.today()

@router.get("/api/vault")
def list_vault(db: Session = Depends(get_db), _=house_auth):
    return [vault_json(v, db) for v in db.scalars(select(VaultEntry).order_by(VaultEntry.kind, VaultEntry.name))]

@router.post("/api/vault")
def create_vault(body: VaultBody, db: Session = Depends(get_db), _=house_auth):
    if not body.name or not body.name.strip():
        raise HTTPException(400, "Give it a name")
    v = VaultEntry(name=body.name.strip())
    apply_vault(v, body)
    db.add(v)
    db.commit()
    return vault_json(v, db)

@router.patch("/api/vault/{vid}")
def patch_vault(vid: int, body: VaultBody, db: Session = Depends(get_db), _=house_auth):
    v = db.get(VaultEntry, vid) or _404()
    apply_vault(v, body)
    db.commit()
    return vault_json(v, db)

@router.delete("/api/vault/{vid}")
def delete_vault(vid: int, db: Session = Depends(get_db), _=house_auth):
    v = db.get(VaultEntry, vid) or _404()
    for c in db.scalars(select(Chore).where(Chore.vehicle_id == v.id)):
        c.vehicle_id = c.every_miles = c.last_miles = None
    db.delete(v)
    db.commit()
    return {"ok": True}

@router.post("/api/vault/{vid}/files")
async def add_vault_file(vid: int, file: UploadFile = File(...), db: Session = Depends(get_db), _=house_auth):
    v = db.get(VaultEntry, vid) or _404()
    data = await file.read()
    if len(data) > MAX_FILE:
        raise HTTPException(400, "That file is too big (15 MB max)")
    db.add(VaultFile(entry_id=v.id, filename=(file.filename or "file")[:200],
                     content_type=file.content_type or "application/octet-stream", size=len(data), data=data))
    db.commit()
    return vault_json(v, db)

@router.get("/api/vault/files/{fid}")
def get_vault_file(fid: int, db: Session = Depends(get_db), _=house_auth):
    f = db.scalar(select(VaultFile).options(undefer(VaultFile.data)).where(VaultFile.id == fid)) or _404()
    disp = "inline" if f.content_type.startswith(("image/", "application/pdf")) else "attachment"
    return Response(f.data, media_type=f.content_type,
                    headers={"Content-Disposition": f'{disp}; filename="{f.filename}"'})

@router.delete("/api/vault/files/{fid}")
def delete_vault_file(fid: int, db: Session = Depends(get_db), _=house_auth):
    f = db.get(VaultFile, fid) or _404()
    db.delete(f)
    db.commit()
    return {"ok": True}

# ----- budgets -----
