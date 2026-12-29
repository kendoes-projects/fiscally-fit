"""Sign-in safety: idle sign-out, "sign out everywhere", login history with new-device alerts, a PIN lock, and the
browser security headers.

Sessions live in a signed cookie. Each one carries:
  uid   who is signed in
  ep    the person's session "epoch": bumping it (Sign out everywhere, a password change) ends every other session
  iat   when it started (sessions end after 30 days no matter what)
  seen  last activity (sessions end after the person's idle limit; the PIN lock kicks in after the lock limit)
  dev   a short device id, for the login history
  lk    1 while the PIN lock is showing"""
import hashlib
import re
import time
from datetime import datetime, timedelta

from fastapi import HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import security, settings_store
from .models import LoginEvent, User

MAX_AGE = 30 * 24 * 3600
IDLE_CHOICES = {15: "15 minutes", 60: "1 hour", 480: "8 hours", 1440: "1 day", 10080: "7 days", 43200: "30 days"}
LOCK_CHOICES = {0: "Off", 1: "1 minute", 5: "5 minutes", 15: "15 minutes", 60: "1 hour"}
PIN_TRIES = 5


# ---------- per-person settings ----------

def prefs(db: Session) -> dict:
    idle = int(settings_store.get(db, "idle_minutes") or 10080)
    lock = int(settings_store.get(db, "lock_minutes") or 0)
    return {"idle_minutes": idle if idle in IDLE_CHOICES else 10080, "lock_minutes": lock if lock in LOCK_CHOICES else 0,
            "pin_set": bool(settings_store.get(db, "pin_hash")), "new_device_alert": (settings_store.get(db, "new_device_alert") or "true") == "true",
            "idle_choices": IDLE_CHOICES, "lock_choices": LOCK_CHOICES}


def save_prefs(db: Session, idle: int | None, lock: int | None, alert: bool | None) -> dict:
    if idle in IDLE_CHOICES:
        settings_store.put(db, "idle_minutes", str(idle))
    if lock in LOCK_CHOICES:
        if lock and not settings_store.get(db, "pin_hash"):
            raise HTTPException(400, "Set a PIN first")
        settings_store.put(db, "lock_minutes", str(lock))
    if alert is not None:
        settings_store.put(db, "new_device_alert", "true" if alert else "false")
    db.commit()
    return prefs(db)


def set_pin(db: Session, user: User, password: str, pin: str | None) -> dict:
    if not security.verify_password(password or "", user.password_hash):
        raise HTTPException(400, "Your password isn't right")
    if pin:
        if not re.fullmatch(r"\d{4,8}", pin):
            raise HTTPException(400, "Use 4 to 8 digits")
        settings_store.put(db, "pin_hash", security.hash_password(pin))
        if not int(settings_store.get(db, "lock_minutes") or 0):
            settings_store.put(db, "lock_minutes", "5")
    else:
        settings_store.put(db, "pin_hash", "")
        settings_store.put(db, "lock_minutes", "0")
    db.commit()
    return prefs(db)


# ---------- sessions ----------

def device_of(request: Request) -> tuple[str, str]:
    """A readable device name and a short id for it (browser + system, not the exact version)."""
    ua = request.headers.get("user-agent", "")
    os_ = next((n for p, n in [(r"iPhone|iPad", "iPhone/iPad"), (r"Android", "Android"), (r"Windows", "Windows"),
                               (r"Mac OS X|Macintosh", "Mac"), (r"CrOS", "Chromebook"), (r"Linux", "Linux")] if re.search(p, ua)), "Unknown system")
    br = next((n for p, n in [(r"Edg/", "Edge"), (r"OPR/|Opera", "Opera"), (r"Firefox/", "Firefox"), (r"CriOS|Chrome/", "Chrome"),
                              (r"Safari/", "Safari"), (r"python|curl|httpx|testclient", "a script")] if re.search(p, ua, re.I)), "a browser")
    name = f"{br} on {os_}"
    return name, hashlib.sha256(name.encode()).hexdigest()[:12]


def start(request: Request, db: Session, user: User, method: str = "password") -> None:
    name, dev = device_of(request)
    now = int(time.time())
    request.session.clear()
    request.session.update({"uid": user.id, "ep": user.session_epoch or 0, "iat": now, "seen": now, "dev": dev})
    record(db, request, user, True, method)


def check(request: Request, db: Session, user: User | None) -> User:
    """Called on every signed-in request: enforces the epoch, the 30-day limit, idle sign-out and the PIN lock."""
    s = request.session
    if not user or user.active is False:
        s.clear()
        raise HTTPException(401, "Not signed in")
    now = int(time.time())
    if s.get("ep", 0) != (user.session_epoch or 0):
        s.clear()
        raise HTTPException(401, "You were signed out (signed out everywhere, or your password changed)")
    if now - int(s.get("iat") or now) > MAX_AGE:
        s.clear()
        raise HTTPException(401, "Signed out: sessions last 30 days at most")
    from .access import acting_as
    with acting_as(user):
        p = prefs(db)
    seen = int(s.get("seen") or now)
    if now - seen > p["idle_minutes"] * 60:
        s.clear()
        raise HTTPException(401, "Signed out after a while without activity")
    path = request.url.path
    if p["pin_set"] and p["lock_minutes"] and now - seen > p["lock_minutes"] * 60:
        s["lk"] = 1
    if s.get("lk") and p["pin_set"] and not path.startswith(("/api/auth/unlock", "/api/auth/status", "/api/auth/logout")):
        raise HTTPException(423, "locked")
    if now - seen > 30 and "x-background" not in request.headers:  # a page refreshing itself isn't someone using it
        s["seen"] = now
    return user


def unlock(request: Request, db: Session, user: User, pin: str) -> dict:
    from . import twofactor
    key = f"pin:{user.id}"  # counted on the server: replaying an older cookie can't reset the tries
    stored = settings_store.get(db, "pin_hash")
    if stored and security.verify_password(pin or "", stored):
        request.session.pop("lk", None)
        request.session["seen"] = int(time.time())
        twofactor.cleared(key)
        return {"ok": True}
    twofactor.failed(key)
    fails = twofactor.tries(key)
    if fails >= PIN_TRIES:
        twofactor.cleared(key)
        record(db, request, user, False, "pin", "too many wrong PINs: signed out")
        sign_out_everywhere(request, db, user, keep_this=False)  # old copies of this cookie stop working too
        request.session.clear()
        raise HTTPException(401, "Too many wrong PINs. Sign in again with your password.")
    raise HTTPException(400, f"Wrong PIN. {PIN_TRIES - fails} tr{'y' if PIN_TRIES - fails == 1 else 'ies'} left.")


def sign_out_everywhere(request: Request, db: Session, user: User, keep_this: bool = True) -> None:
    u = db.get(User, user.id) or user
    u.session_epoch = (u.session_epoch or 0) + 1
    db.commit()
    if keep_this:
        request.session["ep"] = u.session_epoch


# ---------- login history ----------

def record(db: Session, request: Request, user: User | None, ok: bool, method: str = "password", note: str | None = None,
           username: str | None = None) -> None:
    name, dev = device_of(request)
    addr = request.client.host if request.client else None
    new_device = False
    if ok and user is not None:
        seen_before = db.scalar(select(LoginEvent.id).where(LoginEvent.user_id == user.id, LoginEvent.ok.is_(True),
                                                            LoginEvent.device_id == dev).limit(1))
        any_before = db.scalar(select(LoginEvent.id).where(LoginEvent.user_id == user.id, LoginEvent.ok.is_(True)).limit(1))
        new_device = bool(any_before) and not seen_before
    db.add(LoginEvent(user_id=user.id if user else None, username=(username or (user.username if user else ""))[:80], ok=ok,
                      method=method, device=name, device_id=dev, ip=addr, note=note or ("new device" if new_device else None)))
    # keep a year of history
    db.query(LoginEvent).filter(LoginEvent.at < datetime.now() - timedelta(days=365)).delete()
    db.commit()
    if new_device and user is not None:
        _alert(db, user, name, addr)


def _alert(db: Session, user: User, device: str, addr: str | None) -> None:
    from . import notify
    from .access import acting_as
    with acting_as(user):
        if (settings_store.get(db, "new_device_alert") or "true") != "true":
            return
        try:
            notify.push(db, "New sign-in to Fiscally Fit", f"{user.name} signed in from {device}{f' ({addr})' if addr else ''}. "
                        "If this wasn't you, change your password and use Sign out everywhere.", "/settings", tags="lock", priority=4)
        except Exception:  # noqa: BLE001
            pass


def history(db: Session, user: User, limit: int = 25) -> list[dict]:
    rows = db.scalars(select(LoginEvent).where(LoginEvent.user_id == user.id).order_by(LoginEvent.at.desc(), LoginEvent.id.desc()).limit(limit))
    return [{"at": e.at.isoformat() if e.at else None, "ok": e.ok, "method": e.method, "device": e.device, "ip": e.ip, "note": e.note}
            for e in rows]


def failed_for_username(db: Session, request: Request, username: str, note: str) -> None:
    user = db.scalar(select(User).where(User.username == username.strip()))
    record(db, request, user, False, "password", note, username=username)


# ---------- browser security headers ----------

CSP = ("default-src 'self'; "
       "script-src 'self' https://cdn.plaid.com; "
       "frame-src 'self' https://cdn.plaid.com https://*.plaid.com; "
       "connect-src 'self' https://*.plaid.com; "
       "img-src 'self' data: blob:; "
       "style-src 'self' 'unsafe-inline'; "
       "font-src 'self' data:; "
       "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'")


def add_headers(app, https: bool) -> None:
    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        h = resp.headers
        h.setdefault("Content-Security-Policy", CSP)
        h.setdefault("X-Frame-Options", "DENY")
        h.setdefault("X-Content-Type-Options", "nosniff")
        h.setdefault("Referrer-Policy", "same-origin")
        h.setdefault("Permissions-Policy", "camera=(self), microphone=(), geolocation=(), payment=()")
        h.setdefault("Cross-Origin-Opener-Policy", "same-origin-allow-popups")
        if request.url.path.startswith("/api/"):
            h.setdefault("Cache-Control", "no-store")
        if https:
            h.setdefault("Strict-Transport-Security", "max-age=15552000")
        return resp
