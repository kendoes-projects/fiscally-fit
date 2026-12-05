"""API routes for the house-assistant features."""
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from .. import goals
from ..db import get_db
from .deps import auth, check_book, current_user

router = APIRouter()

@router.get("/api/debt/growth")
def debt_growth(months: int = 12, db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import debt_growth as dg
    return dg.build(db, max(3, min(months, 36)))

@router.get("/api/statement")
def monthly_statement(book: str = "personal", month: str | None = None, db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(book)
    from .. import statement
    try:
        m = date.fromisoformat((month or "") + "-01") if month else (date.today().replace(day=1) - timedelta(days=1)).replace(day=1)
    except ValueError:
        raise HTTPException(400, "Month should look like 2026-11")
    return statement.build(db, book, m)

@router.get("/api/debt")
def get_debt(db: Session = Depends(get_db), _=auth):
    from .. import debt
    return debt.total(db)

@router.get("/api/payoff")
def get_payoff(extra: float = 0, db: Session = Depends(get_db), _=auth):
    return goals.payoff_plan(db, max(0.0, extra))

# ----- receipts -----
