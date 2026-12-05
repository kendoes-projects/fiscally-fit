"""API routes for the house-assistant features."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import Account
from .deps import current_user

router = APIRouter()

@router.get("/api/wealth/investments")
def wealth_investments(db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import wealth
    return wealth.investments(db)

@router.get("/api/wealth/tax")
def wealth_tax(year: int | None = None, db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import wealth
    return wealth.tax_accounts(db, year)

@router.put("/api/wealth/tax/{aid}")
def wealth_tax_set(aid: int, body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import wealth
    from ..access import account_clause
    a = db.scalar(select(Account).where(Account.id == aid, account_clause(Account, "personal")))
    if a is None:
        raise HTTPException(404, "Unknown account")
    wealth.set_contribution(db, aid, int(body.get("year") or date.today().year), body.get("amount"))
    return wealth.tax_accounts(db, int(body.get("year") or date.today().year))

@router.get("/api/wealth/retirement")
def wealth_retirement(db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import wealth
    return wealth.retirement(db)

@router.put("/api/wealth/prefs")
def wealth_prefs(body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import wealth
    try:
        return wealth.save_prefs(db, body)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
