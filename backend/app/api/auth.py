import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import config, house, security
from ..db import get_db
from ..models import User
from ..seed import seed_personal
from .deps import current_user
from .schemas import Credentials
from .serializers import user_json

log = logging.getLogger("finance")
router = APIRouter()

@router.get("/api/auth/status")
def auth_status(request: Request, db: Session = Depends(get_db)):
    has_user = db.scalar(select(func.count(User.id))) > 0
    uid = request.session.get("uid")
    user = db.get(User, uid) if uid else None
    if user and user.active is False:
        user = None
    if user and request.session.get("ep", 0) != (user.session_epoch or 0):
        user = None
    lock_minutes = 0
    if user:
        from .. import signin
        from ..access import acting_as
        with acting_as(user):
            sp = signin.prefs(db)
        lock_minutes = sp["lock_minutes"] if sp["pin_set"] else 0
    return {"setup_needed": not has_user, "logged_in": bool(user), "locked": bool(user and request.session.get("lk")),
            "demo": config.DEMO_MODE,
            "lock_minutes": lock_minutes,
            "username": user.username if user else None,
            "user": user_json(user) if user else None, "people": house.people()}

@router.post("/api/auth/setup")
def auth_setup(body: Credentials, request: Request, db: Session = Depends(get_db)):
    if db.scalar(select(func.count(User.id))) > 0:
        raise HTTPException(400, "Already set up")
    if len(body.password) < 8:
        raise HTTPException(400, "Use a password of at least 8 characters")
    user = User(username=body.username.strip(), password_hash=security.hash_password(body.password),
                is_admin=True, house_access=True, house_slot="a", active=True)
    db.add(user)
    db.commit()
    seed_personal(db, user.id)
    house.refresh_people(db)
    from .. import signin
    signin.start(request, db, user, "setup")
    return {"ok": True}

@router.post("/api/auth/login")
def login(body: Credentials, request: Request, db: Session = Depends(get_db)):
    from .. import twofactor as tf
    addr = request.client.host if request.client else "?"
    wait = tf.blocked(addr)
    if wait:
        raise HTTPException(429, f"Too many tries. Wait {max(1, wait // 60)} minute{'s' if wait >= 120 else ''} and try again.")
    from .. import signin
    user = db.scalar(select(User).where(User.username == body.username.strip()))
    if not user or not security.verify_password(body.password, user.password_hash):
        tf.failed(addr)
        signin.failed_for_username(db, request, body.username, "wrong password" if user else "unknown username")
        raise HTTPException(401, "Wrong username or password")
    if user.active is False:
        raise HTTPException(403, "This account has been turned off")
    if user.totp_secret:
        code = (body.code or "").strip()
        if not code:
            raise HTTPException(401, "code_required")
        secret = tf.secret_of(user)
        if secret and tf.check_code(secret, code):
            pass
        else:
            left = tf.use_backup(user.totp_backup, code)
            if left is None:
                tf.failed(addr)
                signin.record(db, request, user, False, "2fa", "wrong code")
                raise HTTPException(401, "That code didn't work. Use the 6-digit code from your authenticator app, or a backup code.")
            user.totp_backup = left
            db.commit()
    tf.cleared(addr)
    signin.start(request, db, user, "2fa" if user.totp_secret else "password")
    return {"ok": True}

# sign-in safety: idle sign-out, PIN lock, sign out everywhere, login history
class SecurityPrefs(BaseModel):
    idle_minutes: int | None = None
    lock_minutes: int | None = None
    new_device_alert: bool | None = None

class PinBody(BaseModel):
    password: str
    pin: str | None = None

@router.get("/api/auth/security")
def security_get(db: Session = Depends(get_db), user=Depends(current_user)):
    from .. import signin
    return {**signin.prefs(db), "history": signin.history(db, user)}

@router.put("/api/auth/security")
def security_put(body: SecurityPrefs, db: Session = Depends(get_db), user=Depends(current_user)):
    from .. import signin
    return signin.save_prefs(db, body.idle_minutes, body.lock_minutes, body.new_device_alert)

@router.post("/api/auth/pin")
def pin_set(body: PinBody, db: Session = Depends(get_db), user=Depends(current_user)):
    from .. import signin
    return signin.set_pin(db, user, body.password, body.pin)

@router.post("/api/auth/unlock")
def pin_unlock(body: dict, request: Request, db: Session = Depends(get_db), user=Depends(current_user)):
    from .. import signin
    return signin.unlock(request, db, user, str(body.get("pin", "")))

@router.post("/api/auth/lock")
def lock_now(request: Request, db: Session = Depends(get_db), user=Depends(current_user)):
    from .. import signin
    if not signin.prefs(db)["pin_set"]:
        raise HTTPException(400, "Set a PIN first")
    request.session["lk"] = 1
    return {"locked": True}

@router.post("/api/auth/signout-all")
def signout_all(request: Request, db: Session = Depends(get_db), user=Depends(current_user)):
    from .. import signin
    signin.sign_out_everywhere(request, db, user, keep_this=True)
    return {"ok": True}

# two-step login
@router.post("/api/auth/2fa/start")
def tfa_start(request: Request, db: Session = Depends(get_db), user=Depends(current_user)):
    from .. import twofactor as tf
    secret = tf.new_secret()
    request.session["tfa_pending"] = secret
    u = tf.uri(secret, user.username)
    return {"secret": secret, "uri": u, "qr": tf.qr_svg(u)}

@router.post("/api/auth/2fa/confirm")
def tfa_confirm(body: dict, request: Request, db: Session = Depends(get_db), user=Depends(current_user)):
    from .. import twofactor as tf
    secret = request.session.get("tfa_pending")
    if not secret:
        raise HTTPException(400, "Start again: scan the new QR code")
    if not tf.check_code(secret, str(body.get("code", ""))):
        raise HTTPException(400, "That code didn't match. Check your phone's clock is right and try the newest code.")
    codes, stored = tf.backup_codes()
    user.totp_secret, user.totp_backup = tf.seal(secret), stored
    request.session.pop("tfa_pending", None)
    db.commit()
    return {"on": True, "backup_codes": codes}

@router.post("/api/auth/2fa/off")
def tfa_off(body: dict, db: Session = Depends(get_db), user=Depends(current_user)):
    if not security.verify_password(str(body.get("password", "")), user.password_hash):
        raise HTTPException(400, "Wrong password")
    user.totp_secret = user.totp_backup = None
    db.commit()
    return {"on": False}

@router.post("/api/auth/2fa/backup")
def tfa_new_backup(body: dict, db: Session = Depends(get_db), user=Depends(current_user)):
    from .. import twofactor as tf
    if not user.totp_secret:
        raise HTTPException(400, "Two-step login is off")
    if not security.verify_password(str(body.get("password", "")), user.password_hash):
        raise HTTPException(400, "Wrong password")
    codes, stored = tf.backup_codes()
    user.totp_backup = stored
    db.commit()
    return {"backup_codes": codes}

@router.post("/api/auth/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}
