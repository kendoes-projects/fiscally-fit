"""People: invite links, the admin's controls, password resets and each person's own account settings."""
import secrets
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .. import house, security
from ..db import get_db
from ..models import (
    Account,
    Bill,
    Budget,
    Category,
    Goal,
    Invite,
    Notification,
    Receipt,
    RecurringOverride,
    Rule,
    Setting,
    User,
)
from ..seed import seed_personal
from .deps import admin_user, current_user
from .serializers import user_json


class InviteBody(BaseModel):
    note: str | None = None
    house_access: bool = False
    house_slot: str | None = None
    days: int = 7


class UserPatch(BaseModel):
    display_name: str | None = None
    house_access: bool | None = None
    house_slot: str | None = None
    clear_slot: bool = False
    is_admin: bool | None = None
    active: bool | None = None


class JoinBody(BaseModel):
    username: str | None = None
    display_name: str | None = None
    password: str


class MeBody(BaseModel):
    display_name: str | None = None
    current_password: str | None = None
    new_password: str | None = None


def _valid_invite(db: Session, token: str) -> Invite:
    inv = db.scalar(select(Invite).where(Invite.token == token))
    if not inv or inv.used_at or inv.expires_at < datetime.now():
        raise HTTPException(404, "This link has expired or was already used. Ask for a new one.")
    return inv


def _set_slot(db: Session, user: User, slot: str | None) -> None:
    if slot not in (None, "a", "b"):
        raise HTTPException(400, "Pick one of the two bill-split spots")
    if slot:
        for other in db.scalars(select(User).where(User.house_slot == slot, User.id != user.id)):
            other.house_slot = None
    user.house_slot = slot


def _admins(db: Session) -> int:
    return db.scalar(select(func.count(User.id)).where(User.is_admin.is_(True), User.active.is_not(False)))

router = APIRouter()

@router.post("/api/users/{uid}/reset-two-step")
def reset_two_step(uid: int, db: Session = Depends(get_db), _=Depends(admin_user)):
    """For a lost phone: turns two-step login off for that person so they can sign in and set it up again."""
    u = db.get(User, uid)
    if u is None:
        raise HTTPException(404, "Not found")
    u.totp_secret = u.totp_backup = None
    db.commit()
    return user_json(u)

@router.get("/api/users")
def list_users(db: Session = Depends(get_db), _=Depends(admin_user)):
    users = [user_json(u) for u in db.scalars(select(User).order_by(User.id))]
    invites = [{"id": i.id, "kind": i.kind, "note": i.note, "house_access": i.house_access, "house_slot": i.house_slot,
                "path": f"/join/{i.token}", "expires_at": i.expires_at.isoformat(), "user_id": i.user_id}
               for i in db.scalars(select(Invite).where(Invite.used_at.is_(None), Invite.expires_at > datetime.now())
                                   .order_by(Invite.id.desc()))]
    return {"users": users, "invites": invites}

@router.post("/api/invites")
def create_invite(body: InviteBody, db: Session = Depends(get_db), _=Depends(admin_user)):
    if body.house_slot not in (None, "a", "b"):
        raise HTTPException(400, "Pick one of the two bill-split spots")
    inv = Invite(token=secrets.token_urlsafe(24), kind="join", note=(body.note or "").strip()[:80] or None,
                 house_access=body.house_access, house_slot=body.house_slot if body.house_access else None,
                 expires_at=datetime.now() + timedelta(days=max(1, min(30, body.days))))
    db.add(inv)
    db.commit()
    return {"id": inv.id, "path": f"/join/{inv.token}", "expires_at": inv.expires_at.isoformat()}

@router.delete("/api/invites/{iid}")
def cancel_invite(iid: int, db: Session = Depends(get_db), _=Depends(admin_user)):
    inv = db.get(Invite, iid)
    if inv:
        db.delete(inv)
        db.commit()
    return {"ok": True}

@router.post("/api/users/{uid}/reset")
def reset_link(uid: int, db: Session = Depends(get_db), _=Depends(admin_user)):
    u = db.get(User, uid)
    if not u:
        raise HTTPException(404, "Not found")
    inv = Invite(token=secrets.token_urlsafe(24), kind="reset", user_id=u.id, note=u.name,
                 expires_at=datetime.now() + timedelta(days=2))
    db.add(inv)
    db.commit()
    return {"path": f"/join/{inv.token}", "expires_at": inv.expires_at.isoformat()}

@router.patch("/api/users/{uid}")
def patch_user(uid: int, body: UserPatch, db: Session = Depends(get_db), me: User = Depends(admin_user)):
    u = db.get(User, uid)
    if not u:
        raise HTTPException(404, "Not found")
    if u.id == me.id and (body.is_admin is False or body.active is False) and _admins(db) <= 1:
        raise HTTPException(400, "You're the only admin. Make someone else an admin first.")
    if body.display_name is not None:
        u.display_name = body.display_name.strip()[:80] or None
    if body.house_access is not None:
        u.house_access = body.house_access
        if not body.house_access:
            u.house_slot = None
    if body.clear_slot:
        u.house_slot = None
    elif body.house_slot is not None:
        if not u.house_access:
            raise HTTPException(400, "Give them House access first")
        _set_slot(db, u, body.house_slot)
    if body.is_admin is not None:
        u.is_admin = body.is_admin
    if body.active is not None:
        u.active = body.active
    db.commit()
    house.refresh_people(db)
    return user_json(u)

@router.delete("/api/users/{uid}")
def delete_user(uid: int, db: Session = Depends(get_db), me: User = Depends(admin_user)):
    """Removes the person and everything on their Personal side. Shared House data stays."""
    u = db.get(User, uid)
    if not u:
        raise HTTPException(404, "Not found")
    if u.id == me.id:
        raise HTTPException(400, "You can't remove your own account")
    for a in db.scalars(select(Account).where(Account.owner_id == u.id)):
        if a.book == "house":
            continue  # a shared House account keeps working; nobody personally owns it anymore
        db.delete(a)
    db.execute(delete(Category).where(Category.book == "personal", Category.owner_id == u.id))
    db.execute(delete(Rule).where(Rule.book == "personal", Rule.owner_id == u.id))
    for model in (Goal, Notification, RecurringOverride):
        db.execute(delete(model).where(model.owner_id == u.id))
    db.execute(delete(Bill).where(Bill.book == "personal", Bill.owner_id == u.id))
    db.execute(delete(Budget).where(Budget.book == "personal", Budget.owner_id == u.id))
    db.execute(delete(Receipt).where(Receipt.owner_id == u.id, Receipt.transaction_id.is_(None)))
    db.execute(delete(Setting).where(Setting.key.like(f"u{u.id}:%")))
    db.execute(delete(Invite).where(Invite.user_id == u.id))
    db.delete(u)
    db.commit()
    house.refresh_people(db)
    return {"ok": True}

# ----- public: open an invite or reset link -----
@router.get("/api/join/{token}")
def join_info(token: str, db: Session = Depends(get_db)):
    inv = _valid_invite(db, token)
    user = db.get(User, inv.user_id) if inv.kind == "reset" and inv.user_id else None
    return {"kind": inv.kind, "note": inv.note, "username": user.username if user else None,
            "house_access": inv.house_access}

@router.post("/api/join/{token}")
def join(token: str, body: JoinBody, request: Request, db: Session = Depends(get_db)):
    inv = _valid_invite(db, token)
    if len(body.password) < 8:
        raise HTTPException(400, "Use a password of at least 8 characters")
    if inv.kind == "reset":
        u = db.get(User, inv.user_id)
        if not u:
            raise HTTPException(404, "That account no longer exists")
        u.password_hash = security.hash_password(body.password)
    else:
        username = (body.username or "").strip()
        if not username:
            raise HTTPException(400, "Pick a username")
        if db.scalar(select(User).where(func.lower(User.username) == username.lower())):
            raise HTTPException(400, "That username is taken")
        u = User(username=username, display_name=(body.display_name or "").strip() or None,
                 password_hash=security.hash_password(body.password), is_admin=False,
                 house_access=inv.house_access, active=True)
        db.add(u)
        db.flush()
        if inv.house_access and inv.house_slot:
            _set_slot(db, u, inv.house_slot)
    inv.used_at = datetime.now()
    db.commit()
    seed_personal(db, u.id)
    house.refresh_people(db)
    from .. import signin
    signin.sign_out_everywhere(request, db, u, keep_this=False)  # a password reset ends old sessions
    signin.start(request, db, db.get(User, u.id), "invite")
    return {"ok": True}

# ----- your own account -----
@router.patch("/api/me")
def update_me(body: MeBody, request: Request, db: Session = Depends(get_db), me: User = Depends(current_user)):
    u = db.get(User, me.id)
    if body.display_name is not None:
        u.display_name = body.display_name.strip()[:80] or None
    if body.new_password:
        if not body.current_password or not security.verify_password(body.current_password, u.password_hash):
            raise HTTPException(400, "Your current password isn't right")
        if len(body.new_password) < 8:
            raise HTTPException(400, "Use a password of at least 8 characters")
        u.password_hash = security.hash_password(body.new_password)
        u.session_epoch = (u.session_epoch or 0) + 1  # other devices are signed out; this one stays
        request.session["ep"] = u.session_epoch
    db.commit()
    house.refresh_people(db)
    return user_json(u)
