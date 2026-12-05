"""API routes for the house-assistant features."""
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import access, home, share
from ..db import get_db
from ..models import Chore, Item, ShareLink
from .deps import _404, house_auth

router = APIRouter()

class ShareBody(BaseModel):
    label: str = "Shared link"
    can_edit: bool = True


class NameBody(BaseModel):
    name: str


@router.get("/api/shares")
def list_shares(db: Session = Depends(get_db), _=house_auth):
    return [{"id": s.id, "label": s.label, "can_edit": s.can_edit, "path": f"/share/{s.token}",
             "created_at": s.created_at.isoformat() if s.created_at else None}
            for s in db.scalars(select(ShareLink).order_by(ShareLink.id))]

@router.post("/api/shares")
def create_share(body: ShareBody, db: Session = Depends(get_db), _=house_auth):
    s = share.create(db, body.label, body.can_edit)
    return {"id": s.id, "path": f"/share/{s.token}"}

@router.delete("/api/shares/{sid}")
def delete_share(sid: int, db: Session = Depends(get_db), _=house_auth):
    s = db.get(ShareLink, sid) or _404()
    db.delete(s)
    db.commit()
    return {"ok": True}

def link_or_404(db, token, edit=False):
    access.HOUSE.set(True)  # a valid share link opens the House side (and nothing personal) for this request
    access.OWNER.set(None)
    s = share.find(db, token)
    if not s:
        raise HTTPException(404, "This link doesn't work anymore")
    if edit and not s.can_edit:
        raise HTTPException(403, "This link is view-only")
    return s

@router.get("/api/share/{token}")
def share_view(token: str, year: int | None = None, month: int | None = None, db: Session = Depends(get_db)):
    return share.view(db, link_or_404(db, token), year, month)

@router.post("/api/share/{token}/items/{iid}/adjust")
def share_adjust(token: str, iid: int, body: dict, db: Session = Depends(get_db)):
    link_or_404(db, token, edit=True)
    it = db.get(Item, iid) or _404()
    home.adjust(db, it, Decimal(str(body.get("delta", 0))))
    return {"ok": True}

@router.post("/api/share/{token}/items/{iid}/bought")
def share_bought(token: str, iid: int, body: dict, db: Session = Depends(get_db)):
    link_or_404(db, token, edit=True)
    it = db.get(Item, iid) or _404()
    home.adjust(db, it, Decimal(str(body.get("count", 1))))
    it.on_list = False
    db.commit()
    return {"ok": True}

@router.post("/api/share/{token}/list")
def share_add(token: str, body: NameBody, db: Session = Depends(get_db)):
    link_or_404(db, token, edit=True)
    try:
        share.add_to_list(db, body.name)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {"ok": True}

@router.post("/api/share/{token}/chores/{cid}/done")
def share_done(token: str, cid: int, db: Session = Depends(get_db)):
    link_or_404(db, token, edit=True)
    c = db.get(Chore, cid) or _404()
    home.mark_done(db, c)
    return {"ok": True}

@router.get("/api/share/{token}/items/{iid}/photo")
def share_photo(token: str, iid: int, db: Session = Depends(get_db)):
    link_or_404(db, token)
    found = home.get_photo(db, iid) or _404()
    return Response(found[0], media_type=found[1], headers={"Cache-Control": "private, max-age=31536000"})
