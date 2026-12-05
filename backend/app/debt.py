"""Total debt: every credit card and loan you have, added up in one place."""
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .access import account_clause
from .goals import debts as debt_list
from .goals import simulate
from .models import Account, BalanceSnapshot, Loan
from .stats import add_months

GROUPS = [("credit", "Credit cards"), ("student", "Student loans"), ("auto", "Auto loans"), ("other", "Other loans")]
LINKS = {"student": "/debt/student", "auto": "/debt/auto"}


def _group(a: Account, tracked: set[int]) -> str:
    if a.type == "credit":
        return "credit"
    if a.loan_kind == "auto":
        return "auto"
    if a.id in tracked and (a.loan_kind or "student") == "student":
        return "student"
    n = f"{a.name} {a.institution or ''}".lower()
    if any(w in n for w in ("auto", "car ", "vehicle", "motor")):
        return "auto"
    if any(w in n for w in ("student", "nelnet", "mohela", "aidvantage", "navient", "sallie", "edfinancial", "dept of ed")):
        return "student"
    return "other"


def total(db: Session, today: date | None = None) -> dict:
    today = today or date.today()
    tracked = set(db.scalars(select(Loan.account_id).distinct()))
    accts = list(db.scalars(select(Account).where(account_clause(Account, "personal"), Account.hidden.is_(False),
                                                  Account.type.in_(("loan", "credit"))).order_by(Account.name)))
    mins = {d["id"]: d for d in debt_list(db)}
    month_start = today.replace(day=1)
    rows = []
    for a in accts:
        bal = round(float(abs(a.balance or 0)), 2)
        apr = float(a.interest_rate) if a.interest_rate is not None else None
        d = mins.get(a.id)
        limit = None
        if a.type == "credit" and a.available_balance is not None:
            limit = round(bal + float(a.available_balance), 2) if float(a.available_balance) >= 0 else None
        rows.append({
            "id": a.id, "name": a.label, "institution": a.institution or "", "group": _group(a, tracked), "balance": bal,
            "apr": apr, "monthly_interest": round(bal * apr / 100 / 12, 2) if apr else (0.0 if bal == 0 else None),
            "payment": d["minimum"] if d else (float(a.monthly_payment) if a.monthly_payment else None),
            "payment_guessed": bool(d and d["minimum_guessed"]),
            "limit": limit, "utilization": round(bal / limit * 100, 1) if limit else None,
            "as_of": a.balance_date.isoformat() if a.balance_date else None,
            "source": "tracked" if a.id in tracked else "bank" if a.simplefin_id else "manual",
            "link": LINKS.get(_group(a, tracked)) if a.id in tracked else None,
        })
    owing = [r for r in rows if r["balance"] >= 0.01]
    tot = sum(r["balance"] for r in owing)
    groups = []
    for key, label in GROUPS:
        g = [r for r in owing if r["group"] == key]
        if not g:
            continue
        gt = sum(r["balance"] for r in g)
        rated = [r for r in g if r["apr"] is not None]
        groups.append({"key": key, "label": label, "balance": round(gt, 2), "share": round(gt / tot * 100, 1) if tot else 0,
                       "count": len(g), "payment": round(sum(r["payment"] or 0 for r in g), 2),
                       "monthly_interest": round(sum(r["monthly_interest"] or 0 for r in g), 2),
                       "apr": round(sum(r["balance"] * r["apr"] for r in rated) / sum(r["balance"] for r in rated), 2)
                       if rated and sum(r["balance"] for r in rated) else None,
                       "limit": round(sum(r["limit"] or 0 for r in g), 2) if key == "credit" and any(r["limit"] for r in g) else None,
                       "link": LINKS.get(key)})
    rated = [r for r in owing if r["apr"] is not None]
    rated_bal = sum(r["balance"] for r in rated)

    # how the total has moved: month-end balances from the daily balance history
    history = []
    ids = [a.id for a in accts]
    tot_now = sum(r["balance"] for r in rows if r["balance"] >= 0.01)
    if ids:
        snaps = defaultdict(list)
        for s in db.scalars(select(BalanceSnapshot).where(BalanceSnapshot.account_id.in_(ids),
                                                          BalanceSnapshot.date >= add_months(month_start, -12)).order_by(BalanceSnapshot.date)):
            snaps[s.account_id].append((s.date, abs(float(s.balance))))
        for i in range(12, -1, -1):
            end = add_months(month_start, -i + 1) - timedelta(days=1) if i else today
            amt, known = 0.0, True
            for r in rows:
                last = [b for d, b in snaps.get(r["id"], []) if d <= end]
                if last:
                    amt += last[-1]
                elif r["balance"] >= 0.01 and i:
                    known = False  # Fiscally Fit wasn't tracking this debt yet, so the total would be too low
                    break
            if i == 0:
                amt = sum(r["balance"] for r in rows)
            if known:
                history.append({"month": end.strftime("%b %Y"), "date": end.isoformat(), "total": round(amt, 2)})
    change = None
    if len(history) >= 2:
        first = next((h for h in history if h["date"] <= add_months(month_start, -2).isoformat()), history[0])
        change = {"since": first["month"], "amount": round(tot_now - first["total"], 2)}

    payoff = simulate([{"id": r["id"], "name": r["name"], "balance": r["balance"], "apr": r["apr"], "minimum": r["payment"] or 25}
                       for r in owing], 0, "avalanche", rollover=True) if owing else None
    return {
        "today": today.isoformat(), "total": round(tot, 2), "count": len(owing),
        "payment": round(sum(r["payment"] or 0 for r in owing), 2),
        "monthly_interest": round(sum(r["monthly_interest"] or 0 for r in owing), 2),
        "daily_interest": round(sum(r["monthly_interest"] or 0 for r in owing) * 12 / 365, 2),
        "apr": round(sum(r["balance"] * r["apr"] for r in rated) / rated_bal, 2) if rated_bal else None,
        "missing_rates": [r["name"] for r in owing if r["apr"] is None],
        "groups": groups, "accounts": sorted(rows, key=lambda r: ([k for k, _ in GROUPS].index(r["group"]), -r["balance"])),
        "history": history, "change": change,
        "debt_free": payoff["debt_free"] if payoff else None, "payoff_interest": payoff["total_interest"] if payoff else None,
    }
