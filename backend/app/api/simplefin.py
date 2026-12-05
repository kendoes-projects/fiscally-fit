import json
import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import config, settings_store, simplefin, sync
from ..access import personal_clause
from ..db import get_db
from ..models import Account
from .deps import current_user
from .schemas import TokenBody

log = logging.getLogger("finance")
router = APIRouter()

def _plaid_has(db):
    from .. import plaid_sync
    return plaid_sync.has_items(db)

# simplefin
@router.get("/api/simplefin/status")
def sf_status(db: Session = Depends(get_db), _=Depends(current_user)):
    status = settings_store.get(db, "last_sync_status")
    return {"connected": bool(settings_store.get(db, sync.ACCESS_KEY)),
            "last_sync_at": settings_store.get(db, "last_sync_at"),
            "last_status": json.loads(status) if status else None,
            "sync_time": f"{config.SYNC_HOUR:02d}:{config.SYNC_MINUTE:02d}",
            "unassigned_accounts": db.scalar(select(func.count(Account.id)).where(
                Account.book.is_(None), Account.hidden.is_(False), personal_clause(Account.owner_id))),
            "plaid": _plaid_has(db)}

@router.post("/api/simplefin/connect")
def sf_connect(body: TokenBody, db: Session = Depends(get_db), _=Depends(current_user)):
    try:
        access = simplefin.claim(body.token)
    except simplefin.SimpleFINError as exc:
        raise HTTPException(400, str(exc))
    sync.save_access_url(db, access)
    try:
        result = sync.run_sync(db)
    except Exception as exc:  # noqa: BLE001
        return {"ok": True, "sync": {"ok": False, "error": str(exc)}}
    return {"ok": True, "sync": result}

@router.post("/api/simplefin/disconnect")
def sf_disconnect(db: Session = Depends(get_db), _=Depends(current_user)):
    settings_store.put(db, sync.ACCESS_KEY, None)
    db.commit()
    return {"ok": True}

@router.post("/api/sync")
def sync_now(db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import plaid_sync
    plaid = plaid_sync.sync_mine(db) if plaid_sync.has_items(db) else None
    if not sync.get_access_url(db):
        if plaid is None:
            raise HTTPException(400, "No bank connection yet: connect SimpleFIN or Plaid in Settings.")
        return {"ok": plaid["failed"] == 0, "counts": {"new": plaid["new"], "updated": 0}, "errors": plaid["errors"], "plaid": plaid}
    try:
        r = sync.run_sync(db)
    except simplefin.SimpleFINError as exc:
        raise HTTPException(400, str(exc))
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, f"Sync failed: {exc}")
    if plaid:
        r["plaid"] = plaid
        r["errors"] = list(r.get("errors") or []) + plaid["errors"]
    return r

# privacy filter for AI requests
