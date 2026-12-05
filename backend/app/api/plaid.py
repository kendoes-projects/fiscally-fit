import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import access
from .. import plaid_sync as P
from ..access import ensure_account
from ..db import get_db
from ..models import Account, PlaidItem
from .deps import admin_user, current_user

log = logging.getLogger("finance")
router = APIRouter()

class PlaidKeys(BaseModel):
    client_id: str | None = None
    secret: str | None = None
    env: str | None = None

class PlaidExchange(BaseModel):
    public_token: str
    institution: dict | None = None

def _pitem(db, iid):
    it = db.get(PlaidItem, iid)
    if it is None or it.owner_id != access.owner():
        raise HTTPException(404, "Not found")
    return it

def _perr(exc):
    return HTTPException(400, str(exc))

@router.get("/api/plaid")
def plaid_status(db: Session = Depends(get_db), _=Depends(current_user)):
    items = db.scalars(select(PlaidItem).where(PlaidItem.owner_id == access.owner(), PlaidItem.status != "removed")
                       .order_by(PlaidItem.id))
    return {**P.public_config(db), "items": [P.item_json(db, it) for it in items]}

@router.put("/api/plaid/settings")
def plaid_keys(body: PlaidKeys, db: Session = Depends(get_db), _=Depends(admin_user)):
    P.save_config(db, body.client_id, body.secret, body.env)
    try:
        msg = P.check_keys(db)
    except P.PlaidError as exc:
        return {**P.public_config(db), "ok": False, "message": str(exc)}
    return {**P.public_config(db), "ok": True, "message": msg}

@router.post("/api/plaid/link-token")
def plaid_link(item_id: int | None = None, db: Session = Depends(get_db), _=Depends(current_user)):
    try:
        return {"link_token": P.link_token(db, _pitem(db, item_id) if item_id else None)}
    except P.PlaidError as exc:
        raise _perr(exc)

@router.post("/api/plaid/exchange")
def plaid_exchange(body: PlaidExchange, db: Session = Depends(get_db), _=Depends(current_user)):
    try:
        return P.connect(db, body.public_token, body.institution)
    except P.PlaidError as exc:
        raise _perr(exc)

@router.post("/api/plaid/items/{iid}/reconnected")
def plaid_reconnected(iid: int, db: Session = Depends(get_db), _=Depends(current_user)):
    return P.reconnected(db, _pitem(db, iid))

@router.post("/api/plaid/items/{iid}/sync")
def plaid_sync_one(iid: int, db: Session = Depends(get_db), _=Depends(current_user)):
    return P.sync_item(db, _pitem(db, iid))

@router.delete("/api/plaid/items/{iid}")
def plaid_remove(iid: int, db: Session = Depends(get_db), _=Depends(current_user)):
    P.disconnect(db, _pitem(db, iid))
    return {"ok": True}

@router.post("/api/plaid/switch")
def plaid_switch(plaid_account: int, simplefin_account: int, db: Session = Depends(get_db), _=Depends(current_user)):
    pa, sa = ensure_account(db.get(Account, plaid_account)), ensure_account(db.get(Account, simplefin_account))
    if not (pa.simplefin_id or "").startswith("plaid:") or (sa.simplefin_id or "").startswith("plaid:"):
        raise HTTPException(400, "Pick a Plaid account and a SimpleFIN account.")
    return P.switch_to_plaid(db, pa, sa)

# accounts
