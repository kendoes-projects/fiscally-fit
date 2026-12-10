"""Investments, tax-advantaged accounts and a retirement outlook.

Investments: balances over time from the daily balance snapshots; growth = change in balance - money you put in.
Tax-advantaged accounts: contributions this year vs the IRS limit for that kind of account (with catch-ups by age).
Retirement: where today's savings and contributions could get you at three return rates, in today's dollars.
These are estimates to plan with, not investment advice."""
import json
import re
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import settings_store
from .access import account_clause
from .models import Account, BalanceSnapshot, Transaction
from .stats import add_months, book_transactions, classify

TAX_TYPES = {"roth_ira": "Roth IRA", "trad_ira": "Traditional IRA", "401k": "401(k) / 403(b) / TSP",
             "roth_401k": "Roth 401(k)", "hsa": "HSA", "529": "529 college", "brokerage": "Taxable brokerage"}
RETIREMENT = ("roth_ira", "trad_ira", "401k", "roth_401k")

# IRS limits. Sources: IR-2025-111 (2026 401(k)/IRA), IR-2026-136 / Notice 2026-66 (2027 401(k)/IRA),
# Rev. Proc. 2025-19 (2026 HSA), Rev. Proc. 2026-24 (2027 HSA). Check each November (401k/IRA) and May (HSA).
LIMITS = {
    2026: {"ira": 7500, "ira_50": 1100, "401k": 24500, "401k_50": 8000, "401k_60_63": 11250,
           "hsa_self": 4400, "hsa_family": 8750, "hsa_55": 1000},
    2027: {"ira": 7500, "ira_50": 1100, "401k": 25500, "401k_50": 8500, "401k_60_63": 11750,
           "hsa_self": 4500, "hsa_family": 9000, "hsa_55": 1000},
}
RETURN_WORDS = re.compile(r"(dividend|interest|capital gain|reinvest|cap gain|fee|adr|distribution)", re.I)
PREFS = {"birth_year": None, "hsa_coverage": "self", "retire_age": 65, "return_low": 4.0, "return_mid": 6.0,
         "return_high": 8.0, "inflation": 2.5, "withdrawal": 4.0, "monthly_contribution": None, "retire_spending": None,
         "saving_goal_pct": 15.0}


def prefs(db: Session) -> dict:
    try:
        saved = json.loads(settings_store.get(db, "wealth_prefs") or "{}")
    except ValueError:
        saved = {}
    return {**PREFS, **{k: v for k, v in saved.items() if k in PREFS}}


def save_prefs(db: Session, body: dict) -> dict:
    cur = prefs(db)
    for k, v in body.items():
        if k not in PREFS:
            continue
        if k == "hsa_coverage":
            cur[k] = "family" if v == "family" else "self"
        elif v in (None, ""):
            cur[k] = PREFS[k]
        else:
            try:
                cur[k] = int(v) if k in ("birth_year", "retire_age") else float(v)
            except (TypeError, ValueError):
                raise ValueError(f"{k.replace('_', ' ')} should be a number") from None
    if cur["birth_year"] and not 1900 < cur["birth_year"] <= date.today().year:
        raise ValueError("Birth year doesn't look right")
    if not 0 <= cur["saving_goal_pct"] <= 100:
        raise ValueError("Saving goal should be a percent between 0 and 100")
    if not 40 <= int(cur["retire_age"]) <= 85:
        raise ValueError("Retirement age should be between 40 and 85")
    settings_store.put(db, "wealth_prefs", json.dumps(cur))
    db.commit()
    return cur


def _accounts(db: Session) -> list[Account]:
    return [a for a in db.scalars(select(Account).where(account_clause(Account, "personal"), Account.hidden.is_(False)))
            if a.type == "investment" or a.tax_type]


def _bal(db: Session, a: Account, day: date) -> float | None:
    snap = db.scalar(select(BalanceSnapshot).where(BalanceSnapshot.account_id == a.id, BalanceSnapshot.date <= day)
                     .order_by(BalanceSnapshot.date.desc()).limit(1))
    return float(snap.balance) if snap is not None else None


def _flows(db: Session, a: Account, start: date, end: date) -> float:
    """Money put in minus money taken out (not dividends / interest / fees, which are returns)."""
    rows = db.scalars(select(Transaction).where(Transaction.account_id == a.id, Transaction.pending.is_(False),
                                                Transaction.duplicate_of.is_(None), Transaction.posted >= start,
                                                Transaction.posted <= end))
    return sum(float(t.amount) for t in rows if not RETURN_WORDS.search(f"{t.payee} {t.description}"))


def investments(db: Session, today: date | None = None) -> dict:
    today = today or date.today()
    rows = []
    for a in _accounts(db):
        now = float(a.balance or 0)
        periods = {}
        for label, start in (("3m", add_months(today, -3)), ("12m", add_months(today, -12)),
                             ("ytd", date(today.year, 1, 1) - timedelta(days=1))):
            b0 = _bal(db, a, start)
            if b0 is None:
                periods[label] = None
                continue
            put = _flows(db, a, start + timedelta(days=1), today)
            change = now - b0
            periods[label] = {"start": round(b0, 2), "change": round(change, 2), "contributed": round(put, 2),
                              "growth": round(change - put, 2),
                              "growth_pct": round((change - put) / b0 * 100, 1) if b0 > 0 else None}
        rows.append({"id": a.id, "name": a.label, "institution": a.institution, "tax_type": a.tax_type,
                     "tax_label": TAX_TYPES.get(a.tax_type or "", "Not set"), "balance": round(now, 2),
                     "as_of": a.balance_date.isoformat() if a.balance_date else None, "manual": a.is_manual,
                     "periods": periods})
    # monthly total for a chart
    series = []
    for i in range(23, -1, -1):
        m_end = min(add_months(today.replace(day=1), -i + 1) - timedelta(days=1), today)
        vals = [_bal(db, a, m_end) for a in _accounts(db)]
        known = [v for v in vals if v is not None]
        series.append({"month": m_end.strftime("%Y-%m"), "label": m_end.strftime("%b %y"),
                       "total": round(sum(known), 2) if known else None})
    return {"accounts": rows, "total": round(sum(r["balance"] for r in rows), 2), "series": series,
            "tax_types": TAX_TYPES}


def _age(p: dict, on: date) -> int | None:
    return on.year - int(p["birth_year"]) if p.get("birth_year") else None


def limit_for(tax_type: str, year: int, p: dict) -> dict | None:
    lim = LIMITS.get(year)
    if lim is None or tax_type not in ("roth_ira", "trad_ira", "401k", "roth_401k", "hsa"):
        return None
    age = _age(p, date(year, 12, 31))
    if tax_type in ("roth_ira", "trad_ira"):
        base, extra = lim["ira"], lim["ira_50"] if age and age >= 50 else 0
        note = "shared across all your IRAs (Roth + traditional); Roth eligibility also depends on income"
    elif tax_type in ("401k", "roth_401k"):
        extra = 0
        if age and 60 <= age <= 63:
            extra = lim["401k_60_63"]
        elif age and age >= 50:
            extra = lim["401k_50"]
        base = lim["401k"]
        note = "your own deferrals, shared across all your 401(k)/403(b) plans; employer match doesn't count"
    else:
        base = lim["hsa_family"] if p.get("hsa_coverage") == "family" else lim["hsa_self"]
        extra = lim["hsa_55"] if age and age >= 55 else 0
        note = "you and your employer together; needs a high-deductible health plan"
    return {"limit": base + extra, "base": base, "catch_up": extra, "note": note}


def tax_accounts(db: Session, year: int | None = None, today: date | None = None) -> dict:
    today = today or date.today()
    year = year or today.year
    p = prefs(db)
    try:
        manual = json.loads(settings_store.get(db, "tax_contrib") or "{}")
    except ValueError:
        manual = {}
    rows, groups = [], {}
    for a in _accounts(db):
        if a.tax_type not in ("roth_ira", "trad_ira", "401k", "roth_401k", "hsa"):
            continue
        seen = _flows(db, a, date(year, 1, 1), min(date(year, 12, 31), today))
        typed = manual.get(f"{a.id}:{year}")
        got = float(typed) if typed is not None else max(0.0, seen)
        lim = limit_for(a.tax_type, year, p)
        group = "ira" if a.tax_type in ("roth_ira", "trad_ira") else "401k" if a.tax_type in ("401k", "roth_401k") else "hsa"
        rows.append({"id": a.id, "name": a.label, "tax_type": a.tax_type, "tax_label": TAX_TYPES[a.tax_type],
                     "contributed": round(got, 2), "from_bank": round(max(0.0, seen), 2), "typed": typed is not None,
                     "group": group})
        groups.setdefault(group, {"limit": lim, "contributed": 0.0, "accounts": []})
        groups[group]["contributed"] += got
        groups[group]["accounts"].append(a.label)
    months_left = max(1, 12 - today.month + 1) if year == today.year else 12
    out = []
    names = {"ira": "IRAs", "401k": "401(k)-type plans", "hsa": "HSA"}
    for g, v in groups.items():
        lim = v["limit"]
        left = max(0.0, lim["limit"] - v["contributed"]) if lim else None
        out.append({"group": g, "name": names[g], "accounts": v["accounts"], "contributed": round(v["contributed"], 2),
                    "limit": lim, "left": round(left, 2) if left is not None else None,
                    "per_month_to_max": round(left / months_left, 2) if left else 0,
                    "over": bool(lim and v["contributed"] > lim["limit"])})
    return {"year": year, "years": sorted(LIMITS), "limits_known": year in LIMITS, "accounts": rows, "groups": out,
            "age": _age(p, date(year, 12, 31)), "prefs": p, "months_left": months_left,
            "deadline_note": "IRA and HSA contributions for a year can be made until the tax deadline the next April; "
                             "401(k) deferrals must come out of that year's paychecks."}


def set_contribution(db: Session, account_id: int, year: int, amount) -> None:
    try:
        manual = json.loads(settings_store.get(db, "tax_contrib") or "{}")
    except ValueError:
        manual = {}
    key = f"{account_id}:{year}"
    if amount in (None, ""):
        manual.pop(key, None)
    else:
        manual[key] = round(float(amount), 2)
    settings_store.put(db, "tax_contrib", json.dumps(manual))
    db.commit()


def retirement(db: Session, today: date | None = None) -> dict:
    today = today or date.today()
    p = prefs(db)
    accts = _accounts(db)
    saved = sum(float(a.balance or 0) for a in accts if a.tax_type in RETIREMENT or (a.tax_type in (None, "brokerage")
                                                                                       and a.type == "investment"))
    # contributions: typed, else what went into these accounts over the last 6 months
    six = sum(max(0.0, _flows(db, a, add_months(today, -6), today)) for a in accts if a.tax_type != "hsa" and a.tax_type != "529")
    monthly = float(p["monthly_contribution"]) if p["monthly_contribution"] is not None else round(six / 6, 2)
    # spending in retirement: typed, else the last 12 months of Personal spending
    spent = earned = 0.0
    for t in book_transactions(db, "personal", add_months(today.replace(day=1), -12), today.replace(day=1)):
        kind = classify(t, "personal")
        if kind == "expense":
            spent += float(-t.amount)
        elif kind == "income":
            earned += float(t.amount)
    spending = float(p["retire_spending"]) if p["retire_spending"] else round(spent, 2)
    age = _age(p, today)
    out = {"prefs": p, "saved": round(saved, 2), "monthly": monthly, "monthly_detected": round(six / 6, 2),
           "spending": spending, "spending_detected": round(spent, 2), "age": age, "income": round(earned, 2),
           # share of income going into investments, against the goal in prefs
           "saving_pct": round(monthly * 12 / earned * 100, 1) if earned > 0 else None,
           "target": round(spending / (p["withdrawal"] / 100), 2) if p["withdrawal"] else None}
    if age is None:
        out["ready"] = False
        out["reason"] = "Add your birth year to see a retirement outlook."
        return out
    years = max(0, int(p["retire_age"]) - age)
    infl = p["inflation"] / 100
    paths, ends = {}, {}
    for key in ("low", "mid", "high"):
        r = p[f"return_{key}"] / 100
        real = (1 + r) / (1 + infl) - 1  # growth after inflation, so everything is in today's dollars
        bal, path = saved, [{"age": age, "value": round(saved)}]
        for y in range(1, years + 1):
            bal = bal * (1 + real) + monthly * 12 * (1 + real / 2)
            path.append({"age": age + y, "value": round(bal)})
        paths[key], ends[key] = path, round(bal, 2)
    rm = (1 + p["return_mid"] / 100) / (1 + infl) - 1
    gap = max(0.0, (out["target"] or 0) - ends["mid"])
    if years > 0 and gap > 0:
        fv_factor = sum((1 + rm) ** (years - y) for y in range(1, years + 1))  # one deposit a year, grown to the end
        need_monthly = round(monthly + gap / fv_factor / 12, 2)
    else:
        need_monthly = monthly
    out.update({"ready": True, "years": years, "paths": paths, "ends": ends, "gap": round(gap, 2),
                "on_track": ends["mid"] >= (out["target"] or 0), "needed_monthly": need_monthly,
                "income_mid": round(ends["mid"] * p["withdrawal"] / 100, 2)})
    return out
