"""API routes for the house-assistant features."""
from datetime import date

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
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


def _my_account(db: Session, aid: int) -> Account:
    from ..access import account_clause
    a = db.scalar(select(Account).where(Account.id == aid, account_clause(Account, "personal")))
    if a is None:
        raise HTTPException(404, "Unknown account")
    return a

@router.get("/api/wealth/growth")
def wealth_growth(period: str = "12m", start: str | None = None, end: str | None = None,
                  db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import growth
    if period not in (*growth.PERIODS, "custom"):
        raise HTTPException(400, "Unknown period")
    try:
        return growth.report(db, period, start, end)
    except ValueError:
        raise HTTPException(400, "Use dates like 2024-01-31")

@router.put("/api/wealth/growth/accounts/{aid}")
def wealth_growth_holdings(aid: int, body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    """What an account holds: one kind of investment, or a mix in percent."""
    from .. import growth
    try:
        growth.set_holdings(db, _my_account(db, aid), body.get("asset_class"), body.get("asset_mix"))
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return {"ok": True}

@router.post("/api/wealth/growth/accounts/{aid}/history")
def wealth_growth_entry(aid: int, body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    """Type in a past value and/or money put in, for years before the app had this account."""
    from .. import growth
    a = _my_account(db, aid)
    try:
        day = date.fromisoformat(str(body.get("date")))
        bal = None if body.get("balance") in (None, "") else float(body["balance"])
        put = None if body.get("contributed") in (None, "") else float(body["contributed"])
    except (TypeError, ValueError):
        raise HTTPException(400, "Give a date like 2019-12-31 and amounts as numbers")
    if bal is None and not put:
        raise HTTPException(400, "Give a value, an amount put in, or both")
    growth.add_entry(db, a, day, bal, put)
    return {"ok": True}

@router.get("/api/wealth/growth/history-template.csv")
def wealth_growth_template(_=Depends(current_user)):
    from fastapi.responses import Response

    from .. import growth
    return Response(growth.HISTORY_TEMPLATE, media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="investment-history-template.csv"'})

@router.post("/api/wealth/growth/history")
async def wealth_growth_import(file: UploadFile = File(...), db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import growth
    data = await file.read()
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(400, "That file is too big")
    return growth.import_history(db, data.decode("utf-8-sig", "ignore"))


@router.get("/api/wealth/growth/history/summary")
def wealth_growth_history_summary(db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import erase, growth
    return {"accounts": erase.growth_summary(db, growth.investment_accounts(db))}

@router.post("/api/wealth/growth/accounts/{aid}/erase")
def wealth_growth_erase(aid: int, body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    """Erase past years for one account: entered contributions, and values before `before` (or all values if
    `before` is empty). Without "confirm": true it only counts what would go."""
    from .. import erase
    a = _my_account(db, aid)
    try:
        before = date.fromisoformat(body["before"]) if body.get("before") else None
    except ValueError:
        raise HTTPException(400, "Use a date like 2024-01-31")
    return erase.erase_growth(db, a, before, apply=body.get("confirm") is True)
