"""Who is asking, and what they may see.

Each request (and each background job) sets OWNER (the signed-in user's id) and HOUSE (whether they may use
the shared House side). Personal data is filtered by OWNER everywhere; when OWNER isn't set the filter matches
nothing, so a forgotten check fails closed instead of leaking someone else's data.
"""
from contextlib import contextmanager
from contextvars import ContextVar

from fastapi import HTTPException
from sqlalchemy import and_, false, or_

OWNER: ContextVar[int | None] = ContextVar("ledger_owner", default=None)
HOUSE: ContextVar[bool] = ContextVar("ledger_house", default=False)


def owner() -> int | None:
    return OWNER.get()


def has_house() -> bool:
    return HOUSE.get()


@contextmanager
def acting_as(user):
    """For background jobs: run as this user."""
    t1 = OWNER.set(user.id)
    t2 = HOUSE.set(bool(user.house_access))
    try:
        yield
    finally:
        OWNER.reset(t1)
        HOUSE.reset(t2)


@contextmanager
def acting_as_id(uid: int):
    """Like acting_as, from a user id (House access as that user has it)."""
    from .db import SessionLocal
    from .models import User
    with SessionLocal() as s:
        u = s.get(User, uid)
        house = bool(u.house_access) if u else False
    t1, t2 = OWNER.set(uid), HOUSE.set(house)
    try:
        yield
    finally:
        OWNER.reset(t1)
        HOUSE.reset(t2)


def personal_clause(owner_col):
    uid = owner()
    return owner_col == uid if uid is not None else false()


def account_clause(Account, book: str | None = None):
    """Accounts the current user may see, optionally limited to one book."""
    mine = and_(Account.book.is_distinct_from("house"), personal_clause(Account.owner_id))
    house = and_(Account.book == "house", true_if(has_house()))
    if book == "house":
        return house
    if book == "personal":
        return and_(Account.book == "personal", personal_clause(Account.owner_id))
    return or_(mine, house)


def true_if(flag: bool):
    from sqlalchemy import true
    return true() if flag else false()


def check_book(book: str) -> str:
    if book not in ("personal", "house"):
        raise HTTPException(400, "book must be personal or house")
    if book == "house" and not has_house():
        raise HTTPException(403, "You don't have access to the House side")
    return book


def require_house() -> None:
    if not has_house():
        raise HTTPException(403, "You don't have access to the House side")


def can_see_account(acct) -> bool:
    if acct is None:
        return False
    if acct.book == "house":
        return has_house()
    return acct.owner_id is not None and acct.owner_id == owner()


def ensure_account(acct):
    if not can_see_account(acct):
        raise HTTPException(404, "Not found")
    return acct


def ensure_tx(tx):
    if tx is None or not can_see_account(tx.account):
        raise HTTPException(404, "Not found")
    return tx


def can_see_category(cat) -> bool:
    if cat is None:
        return False
    if cat.book == "house":
        return has_house()
    return cat.owner_id is not None and cat.owner_id == owner()


def category_clause(Category, book: str):
    if book == "house":
        return and_(Category.book == "house", true_if(has_house()))
    return and_(Category.book == "personal", personal_clause(Category.owner_id))
