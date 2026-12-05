"""API routes for the house-assistant features."""

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    HTTPException,
    UploadFile,
)
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import db as dbmod
from .. import notify, receipts, settings_store
from ..access import ensure_tx
from ..db import get_db
from ..models import Receipt, Transaction
from .deps import _404, admin_auth, auth
from .serializers import tx_json

router = APIRouter()

class PicksBody(BaseModel):
    picks: list[dict]


class LinkBody(BaseModel):
    transaction_id: int | None = None


class VisionBody(BaseModel):
    model: str



def my_receipt(db: Session, rid: int) -> Receipt:
    r = db.get(Receipt, rid)
    if not receipts.can_see_receipt(db, r):
        _404()
    return r

# ----- categories: rename / recolor -----
@router.get("/api/receipts")
def list_receipts(db: Session = Depends(get_db), _=auth):
    rows = receipts.visible_receipts(db)
    return {"receipts": [receipts.receipt_json(r, db) for r in rows],
            "requests": [tx_json(t) for t in receipts.waiting_requests(db)],
            "vision_model": settings_store.get(db, "ollama_vision_model", ""),
            "hour": notify.get_settings(db)["receipt_hour"]}

@router.post("/api/receipts")
async def upload_receipt(file: UploadFile = File(...), transaction_id: int | None = Form(None),
                         note: str | None = Form(None), db: Session = Depends(get_db), _=auth):
    if transaction_id:
        ensure_tx(db.get(Transaction, transaction_id))
    try:
        r = receipts.add_receipt(db, await file.read(), file.content_type or "", transaction_id, note)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return receipts.receipt_json(r, db)

@router.post("/api/receipts/requests/{tid}/skip")
def skip_receipt(tid: int, db: Session = Depends(get_db), _=auth):
    ensure_tx(db.get(Transaction, tid))
    receipts.skip_request(db, tid)
    return {"ok": True}

@router.post("/api/receipts/process")
def process_now(db: Session = Depends(get_db), _=auth):
    if not settings_store.get(db, "ollama_vision_model", ""):
        raise HTTPException(400, "Pick a vision model in Settings → Local AI first")
    return receipts.process_pending(db)

@router.put("/api/receipts/vision-model")
def set_vision(body: VisionBody, db: Session = Depends(get_db), _=admin_auth):
    name = body.model.strip()
    if name:
        from ..ai import get_settings
        if receipts.can_see_images(get_settings(db)["url"], name) is False:
            raise HTTPException(400, f"{name} can't read pictures, so it can't read receipts. "
                                     f"Pick a vision model, for example {receipts.VISION_HINT} "
                                     f"(download one with: docker exec -it ollama ollama pull qwen2.5vl:7b).")
    settings_store.put(db, "ollama_vision_model", name)
    db.commit()
    return {"ok": True}

@router.get("/api/receipts/{rid}/image")
def receipt_image(rid: int, db: Session = Depends(get_db), _=auth):
    my_receipt(db, rid)
    found = receipts.get_image(db, rid) or _404()
    return Response(found[0], media_type=found[1], headers={"Cache-Control": "private, max-age=31536000"})

@router.get("/api/receipts/{rid}/supplies")
def receipt_supplies(rid: int, db: Session = Depends(get_db), _=auth):
    r = my_receipt(db, rid)
    return receipts.supply_draft(db, r)

@router.post("/api/receipts/{rid}/supplies")
def apply_supplies(rid: int, body: PicksBody, db: Session = Depends(get_db), _=auth):
    r = my_receipt(db, rid)
    return receipts.apply_to_supplies(db, r, body.picks)

@router.post("/api/receipts/{rid}/link")
def link_receipt(rid: int, body: LinkBody, db: Session = Depends(get_db), _=auth):
    r = my_receipt(db, rid)
    if body.transaction_id:
        ensure_tx(db.get(Transaction, body.transaction_id))
    r.transaction_id = body.transaction_id
    r.link_manual = True
    db.commit()
    return receipts.receipt_json(r, db)

class RecheckBody(BaseModel):
    days: int = 35
    reread: bool = False

@router.post("/api/receipts/recheck")
def recheck_receipts(body: RecheckBody, background: BackgroundTasks, db: Session = Depends(get_db), _=auth):
    out = receipts.recheck(db, max(7, min(body.days, 120)), body.reread)
    if out["queued"] and settings_store.get(db, "ollama_vision_model", ""):
        def read_now():
            s = dbmod.SessionLocal()
            try:
                receipts.process_pending(s)
            finally:
                s.close()
        background.add_task(read_now)
        out["reading"] = True
    return out

@router.post("/api/receipts/{rid}/retry")
def retry_receipt(rid: int, db: Session = Depends(get_db), _=auth):
    r = my_receipt(db, rid)
    r.status, r.error = "waiting", None
    db.commit()
    return {"ok": True}

@router.delete("/api/receipts/{rid}")
def delete_receipt(rid: int, db: Session = Depends(get_db), _=auth):
    r = my_receipt(db, rid)
    db.delete(r)
    db.commit()
    return {"ok": True}

# ----- sharing (the housemate's view) -----
