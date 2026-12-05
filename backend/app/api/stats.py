import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import forecast, stats
from ..access import account_clause
from ..db import get_db
from ..models import Account
from .deps import check_book, current_user, parse_day

log = logging.getLogger("finance")
router = APIRouter()

@router.get("/api/stats")
def get_stats(book: str, period: str = "month", anchor: str | None = None, db: Session = Depends(get_db),
              _=Depends(current_user)):
    check_book(book)
    if period not in ("week", "month", "year"):
        raise HTTPException(400, "period must be week, month or year")
    return stats.period_stats(db, book, period, parse_day(anchor))

@router.get("/api/stats/series")
def get_series(book: str, granularity: str = "month", count: int = 12, anchor: str | None = None,
               db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(book)
    return stats.series(db, book, granularity, max(1, min(count, 60)), parse_day(anchor))

@router.post("/api/forecast/retrain")
def forecast_retrain(book: str, db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(book)
    from .. import ml
    m = ml.retrain(db, book)
    return ml.summary(m) if m.get("ready") else m

@router.get("/api/forecast")
def get_forecast(book: str, months: int = 6, db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(book)
    from .. import ml
    model = None
    try:
        model = ml.get(db, book)
    except Exception:
        log.exception("Forecast models couldn't be trained; using the simple rules")
    out = forecast.forecast(db, book, max(1, min(months, 12)), model=model)
    if model and model.get("ready"):
        out["learning"] = ml.summary(model)
        out["expensive"] = ml.expensive_months(model)
    return out

@router.get("/api/networth")
def get_networth(db: Session = Depends(get_db), _=Depends(current_user)):
    return stats.net_worth(db)

@router.get("/api/loans")
def get_loans(db: Session = Depends(get_db), _=Depends(current_user)):
    loans = db.scalars(select(Account).where(Account.type == "loan", Account.hidden.is_(False),
                                             account_clause(Account, "personal")))
    return [stats.loan_info(a) for a in loans]

# house
