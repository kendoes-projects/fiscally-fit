"""API routes for the house-assistant features."""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import notify
from ..access import owner
from ..db import get_db
from ..models import Notification
from .deps import auth

router = APIRouter()

class NotifyBody(BaseModel):
    ntfy_url: str | None = None
    ntfy_topic: str | None = None
    ntfy_token: str | None = None
    app_url: str | None = None
    notify_enabled: bool | None = None
    digest_hour: int | None = None
    large_charge: float | None = None
    receipt_hour: int | None = None
    receipt_min: float | None = None
    receipt_categories: str | None = None
    notify_large: bool | None = None
    notify_anomaly: bool | None = None
    notify_receipts: bool | None = None
    notify_digest: bool | None = None
    notify_settle: bool | None = None
    notify_sync: bool | None = None
    notify_budget: bool | None = None
    notify_wrap: bool | None = None
    wrap_day: int | None = None
    wrap_hour: int | None = None


ADMIN_ONLY_NOTIFY = {"app_url", "receipt_hour"}


@router.get("/api/notify/settings")
def notify_settings(db: Session = Depends(get_db), _=auth):
    return notify.get_settings(db)

@router.put("/api/notify/settings")
def notify_save(body: NotifyBody, db: Session = Depends(get_db), me=auth):
    data = body.model_dump(exclude_none=True)
    if not me.is_admin:  # app-wide settings
        data = {k: v for k, v in data.items() if k not in ADMIN_ONLY_NOTIFY}
    try:
        return notify.save_settings(db, data)
    except ValueError as exc:
        db.rollback()
        raise HTTPException(400, str(exc))

@router.post("/api/notify/test")
def notify_test(db: Session = Depends(get_db), _=auth):
    if not notify.test_push(db):
        raise HTTPException(400, "Couldn't send. " + (notify.LAST_ERROR["msg"] or "Check the ntfy address and topic."))
    return {"ok": True}

@router.post("/api/notify/digest-now")
def digest_now(db: Session = Depends(get_db), _=auth):
    title, lines = notify.digest_text(db)
    sent = notify.push(db, title, "\n".join(lines) or "Nothing needs attention today.", "/", "house")
    return {"lines": lines, "pushed": sent}

@router.get("/api/inbox")
def get_inbox(db: Session = Depends(get_db), _=auth):
    return notify.inbox(db)

@router.post("/api/inbox/read")
def read_all(db: Session = Depends(get_db), _=auth):
    for n in db.scalars(select(Notification).where(Notification.read.is_(False), Notification.owner_id == owner())):
        n.read = True
    db.commit()
    return {"ok": True}

# ----- recurring bills & subscriptions -----
