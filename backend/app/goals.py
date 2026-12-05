"""Savings goals and a debt payoff planner."""
import math
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from .access import account_clause, personal_clause
from .forecast import forecast
from .models import Account, Goal
from .stats import add_months


def monthly_savings_estimate(db: Session) -> float | None:
    f = forecast(db, "personal", 6)
    vals = [m["savings"] for m in f["months"] if "savings" in m]
    return round(sum(vals) / len(vals), 2) if vals else None


def goal_json(db: Session, g: Goal, rate: float | None, today: date | None = None) -> dict:
    today = today or date.today()
    acct = db.get(Account, g.account_id) if g.account_id else None
    if acct is not None and acct.owner_id != g.owner_id:
        acct = None
    current = float(abs(acct.balance)) if acct else float(g.saved or 0)
    target = float(g.target)
    left = max(0.0, target - current)
    months_left = None
    needed = None
    if g.target_date:
        months_left = max(1, (g.target_date.year - today.year) * 12 + g.target_date.month - today.month)
        needed = round(left / months_left, 2)
    if left == 0:
        status = "done"
    elif needed is None:
        status = "no_date"
    elif rate is None:
        status = "no_data"
    else:
        status = "on_track" if rate >= needed else "behind"
    eta = None
    if left > 0 and rate and rate > 0:
        eta = add_months(today.replace(day=1), math.ceil(left / rate)).strftime("%b %Y")
    return {"id": g.id, "name": g.name, "target": target, "current": round(current, 2), "left": round(left, 2),
            "pct": round(min(100.0, current / target * 100), 1) if target else 0.0,
            "target_date": g.target_date.isoformat() if g.target_date else None, "months_left": months_left,
            "needed_per_month": needed, "status": status, "eta": eta,
            "account_id": g.account_id, "account": acct.label if acct else None}


def goals(db: Session) -> dict:
    rate = monthly_savings_estimate(db)
    return {"monthly_savings": rate, "goals": [goal_json(db, g, rate) for g in db.scalars(select(Goal).where(personal_clause(Goal.owner_id)).order_by(Goal.id))]}


# ---------- debt payoff ----------

def debts(db: Session) -> list[dict]:
    out = []
    for a in db.scalars(select(Account).where(account_clause(Account, "personal"), Account.hidden.is_(False),
                                              Account.type.in_(("loan", "credit")))):
        bal = float(abs(a.balance or 0))
        if bal < 0.01:
            continue
        apr = float(a.interest_rate) if a.interest_rate is not None else None
        minimum = float(a.monthly_payment) if a.monthly_payment else None
        guessed = False
        if minimum is None:
            # Typical card minimum: interest plus 1% of the balance, at least $25.
            minimum = round(max(25.0, bal * 0.01 + bal * (apr or 0) / 100 / 12), 2)
            guessed = True
        out.append({"id": a.id, "name": a.label, "type": a.type, "balance": round(bal, 2), "apr": apr,
                    "minimum": minimum, "minimum_guessed": guessed})
    return out


def simulate(ds: list[dict], extra: float, strategy: str, rollover: bool = True, today: date | None = None) -> dict:
    today = today or date.today()
    bal = {d["id"]: d["balance"] for d in ds}
    rate = {d["id"]: (d["apr"] or 0) / 100 / 12 for d in ds}
    mins = {d["id"]: d["minimum"] for d in ds}
    interest = {d["id"]: 0.0 for d in ds}
    paid_off: dict[int, int] = {}
    budget = sum(mins.values()) + extra
    month = 0
    while any(b > 0.005 for b in bal.values()) and month < 600:
        month += 1
        for i in bal:
            if bal[i] > 0:
                it = bal[i] * rate[i]
                interest[i] += it
                bal[i] += it
        left = budget if rollover else None
        for i in bal:
            if bal[i] > 0:
                pay = min(mins[i], bal[i])
                bal[i] -= pay
                if left is not None:
                    left -= pay
        if rollover and left and left > 0:
            order = sorted([i for i in bal if bal[i] > 0], key=lambda i: (-rate[i], bal[i]) if strategy == "avalanche" else (bal[i], -rate[i]))
            for i in order:
                if left <= 0:
                    break
                pay = min(left, bal[i])
                bal[i] -= pay
                left -= pay
        for i in bal:
            if bal[i] <= 0.005 and i not in paid_off:
                paid_off[i] = month
    stuck = month >= 600
    return {"strategy": strategy, "months": None if stuck else month,
            "debt_free": None if stuck else add_months(today.replace(day=1), month).strftime("%b %Y"),
            "total_interest": round(sum(interest.values()), 2),
            "order": [{"id": d["id"], "name": d["name"],
                       "paid_off": add_months(today.replace(day=1), paid_off[d["id"]]).strftime("%b %Y") if d["id"] in paid_off else None}
                      for d in sorted(ds, key=lambda d: paid_off.get(d["id"], 10**6))]}


def payoff_plan(db: Session, extra: float = 0.0) -> dict:
    ds = debts(db)
    if not ds:
        return {"debts": [], "plans": []}
    base = simulate(ds, 0, "avalanche", rollover=False)
    base["strategy"] = "minimums"
    plans = [base, simulate(ds, extra, "avalanche"), simulate(ds, extra, "snowball")]
    return {"debts": ds, "extra": extra, "plans": plans,
            "missing_rates": [d["name"] for d in ds if d["apr"] is None]}
