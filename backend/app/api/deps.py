from datetime import date
from typing import NoReturn

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .. import access, ai
from ..db import get_db
from ..models import User


async def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    """Signed-in user. Also records who is asking, so every query below only sees their data."""
    from .. import signin
    uid = request.session.get("uid")
    user = signin.check(request, db, db.get(User, uid) if uid else None)
    access.OWNER.set(user.id)
    access.HOUSE.set(bool(user.house_access))
    return user


async def house_user(user: User = Depends(current_user)) -> User:
    if not user.house_access:
        raise HTTPException(403, "You don't have access to the House side")
    return user


async def admin_user(user: User = Depends(current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(403, "Only the admin can do that")
    return user


def check_book(book: str) -> str:
    return access.check_book(book)


def parse_day(s: str | None, default: date | None = None) -> date:
    if not s:
        return default or date.today()
    try:
        return date.fromisoformat(s)
    except ValueError:
        raise HTTPException(400, f"Bad date: {s}")

def ai_call(fn):
    try:
        return fn()
    except ai.AIError as exc:
        raise HTTPException(400, str(exc))


def _404() -> NoReturn:
    raise HTTPException(404, "Not found")

def _day(s: str | None) -> date | None:
    if not s:
        return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        raise HTTPException(400, f"Bad date: {s}")


auth = Depends(current_user)  # use as a parameter default: _=auth
house_auth = Depends(house_user)
admin_auth = Depends(admin_user)
