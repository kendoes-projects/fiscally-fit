import logging
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import access, sync
from ..access import account_clause, ensure_account
from ..db import get_db
from ..models import ACCOUNT_TYPES, Account, BalanceSnapshot, Transaction
from ..rules import apply_rules
from .deps import check_book, current_user, parse_day
from .schemas import AccountPatch, BalanceEntry, ManualAccount
from .serializers import account_json, money

log = logging.getLogger("finance")
router = APIRouter()

@router.get("/api/accounts")
def list_accounts(db: Session = Depends(get_db), _=Depends(current_user)):
    return [account_json(a) for a in db.scalars(select(Account).where(account_clause(Account))
                                                 .order_by(Account.book, Account.type, Account.name))]

@router.patch("/api/accounts/{aid}")
def patch_account(aid: int, body: AccountPatch, db: Session = Depends(get_db), _=Depends(current_user)):
    a = ensure_account(db.get(Account, aid))
    if body.clear_book:
        a.book = None
    if body.book is not None:
        a.book = check_book(body.book)
    if body.type is not None:
        if body.type not in ACCOUNT_TYPES:
            raise HTTPException(400, "Unknown account type")
        a.type = body.type
    if body.tax_type is not None:
        from ..wealth import TAX_TYPES
        a.tax_type = body.tax_type if body.tax_type in TAX_TYPES else None
    for field in ("display_name", "hidden", "interest_rate", "original_principal", "monthly_payment"):
        val = getattr(body, field)
        if val is not None:
            setattr(a, field, val)
    db.flush()
    if a.book:
        txs = list(db.scalars(select(Transaction).where(Transaction.account_id == a.id,
                                                        Transaction.category_id.is_(None))))
        apply_rules(db, txs)
    db.commit()
    return account_json(a)

@router.post("/api/accounts")
def create_account(body: ManualAccount, db: Session = Depends(get_db), _=Depends(current_user)):
    if body.type not in ACCOUNT_TYPES:
        raise HTTPException(400, "Unknown account type")
    a = Account(name=body.name, book=check_book(body.book), owner_id=access.owner(), type=body.type, is_manual=True, balance=body.balance,
                balance_date=date.today(), interest_rate=body.interest_rate,
                original_principal=body.original_principal, monthly_payment=body.monthly_payment)
    db.add(a)
    db.flush()
    sync.snapshot(db, a, date.today(), body.balance)
    db.commit()
    return account_json(a)

@router.post("/api/accounts/{aid}/balance")
def add_balance(aid: int, body: BalanceEntry, db: Session = Depends(get_db), _=Depends(current_user)):
    a = ensure_account(db.get(Account, aid))
    day = parse_day(body.date)
    sync.snapshot(db, a, day, body.balance)
    if not a.balance_date or day >= a.balance_date:
        a.balance, a.balance_date = body.balance, day
    db.commit()
    return account_json(a)

@router.get("/api/accounts/{aid}/history")
def account_history(aid: int, db: Session = Depends(get_db), _=Depends(current_user)):
    ensure_account(db.get(Account, aid))
    rows = db.scalars(select(BalanceSnapshot).where(BalanceSnapshot.account_id == aid).order_by(BalanceSnapshot.date))
    return [{"date": s.date.isoformat(), "balance": money(s.balance)} for s in rows]

@router.delete("/api/accounts/{aid}")
def delete_account(aid: int, db: Session = Depends(get_db), _=Depends(current_user)):
    a = ensure_account(db.get(Account, aid))
    if not a.is_manual:
        raise HTTPException(400, "Bank accounts come from SimpleFIN; hide them instead.")
    db.delete(a)
    db.commit()
    return {"ok": True}

# categories
