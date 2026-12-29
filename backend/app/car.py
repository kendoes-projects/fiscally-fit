"""The total cost of the car: loan, gas, insurance, maintenance, registration, parking and tolls in one place,
per month and per mile.

Spending is found two ways: in your car categories (Gas & auto, Car payment...), sorted into kinds by the payee
(a Shell station is gas, Jiffy Lube is maintenance, the RMV is registration); and auto insurers (GEICO, Progressive...)
wherever they're filed. Loan payments come from the Auto loan tab, split into interest and principal.
Miles come from odometer readings you add now and then.
"""
import json
import re
from collections import defaultdict
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import settings_store
from .access import account_clause, category_clause
from .models import Account, Category, Transaction, VaultEntry
from .stats import add_months

KINDS = [("loan", "Loan payments"), ("gas", "Gas"), ("insurance", "Insurance"), ("maintenance", "Maintenance & repairs"),
         ("registration", "Registration, inspection & tax"), ("parking", "Parking & tolls"), ("other", "Other car costs")]
WORDS = {
    "gas": r"shell|mobil|exxon|sunoco|gulf|citgo|\bbp\b|speedway|cumberland|irving|marathon|chevron|valero|wawa|sheetz|"
           r"costco gas|bj'?s gas|sam'?s fuel|circle k|7-eleven|fuel|gas station|\bgas\b|getty|global montello|alltown|"
           r"al prime|prime energy|cumberland farms|stop & go|xtra mart|pride|hess|sunoco|texaco|arco|phillips 66|conoco|76\b",
    "insurance": r"geico|progressive|state farm|allstate|liberty mutual|travelers|usaa|nationwide|farmers ins|safety ins|"
                 r"plymouth rock|arbella|metlife auto|the general|esurance|auto ins",
    "maintenance": r"jiffy|valvoline|midas|meineke|firestone|goodyear|discount tire|tire|pep boys|autozone|advance auto|"
                   r"napa|o'?reilly|lexus|toyota|honda|service center|auto repair|auto body|collision|car wash|oil change|"
                   r"brake|muffler|monro|mavis|safelite|dealership|auto serv|automotive|mechanic|quick lube|lube|transmission|top notch auto|"
                   r"racing|partsprime|\bparts\b|detailin|"
                   r"auto parts|car care|detailing|alignment|wiper|battery",
    "registration": r"\brmv\b|\bdmv\b|registry of motor|inspection|excise|motor vehicle|registration|sticker",
    "parking": r"parking|park mobile|parkmobile|spothero|e-?z ?pass|ezdrive|toll|garage|meter",
}
CAR_CATS = re.compile(r"gas|auto|car\b|car |fuel|transport|vehicle|parking|toll", re.I)
NOT_CAR = re.compile(r"car payment|insurance", re.I)


def _cfg(db: Session) -> dict:
    try:
        return json.loads(settings_store.get(db, "car") or "{}")
    except ValueError:
        return {}


def _save(db: Session, cfg: dict) -> None:
    settings_store.put(db, "car", json.dumps(cfg))
    db.commit()


def _kind(t: Transaction) -> str | None:
    text = re.sub(r"\.", "", f"{t.payee or ''} {t.description or ''}".lower())
    for k in ("insurance", "registration", "parking", "maintenance", "gas"):
        if re.search(WORDS[k], text):
            return k
    return None


def miles_rate(readings: list[dict]) -> float | None:
    """Miles per day, from the first and last odometer readings (at least two weeks apart)."""
    rs = sorted(({"date": date.fromisoformat(r["date"]), "miles": int(r["miles"])} for r in readings), key=lambda r: r["date"])
    if len(rs) < 2 or (rs[-1]["date"] - rs[0]["date"]).days < 14 or rs[-1]["miles"] <= rs[0]["miles"]:
        return None
    return (rs[-1]["miles"] - rs[0]["miles"]) / (rs[-1]["date"] - rs[0]["date"]).days


def summary(db: Session, today: date | None = None) -> dict:
    today = today or date.today()
    cfg = _cfg(db)
    cats = list(db.scalars(select(Category).where(category_clause(Category, "personal"))))
    chosen = set(cfg.get("categories") or [c.id for c in cats if CAR_CATS.search(c.name) and not NOT_CAR.search(c.name)])
    payment_cats = {c.id for c in cats if re.search(r"car payment|auto loan", c.name, re.I)}
    start = add_months(today.replace(day=1), -11)
    months = [add_months(start, i) for i in range(12)]
    key = lambda d: d.strftime("%Y-%m")  # noqa: E731
    table = {key(m): defaultdict(float) for m in months}
    items = defaultdict(list)

    # loan payments from the Auto loan tab (interest vs principal), else the Car payment category
    loan_interest = 0.0
    from . import loans
    tok = loans.KIND.set("auto")
    try:
        ov = loans.overview(db) if loans.loan_accounts(db) else None
    finally:
        loans.KIND.reset(tok)
    loan_tx = set()
    if ov:
        for p in ov.get("payments", []):
            if p.get("ignored"):
                continue
            d = date.fromisoformat(p["date"])
            if d >= start and key(d) in table:
                table[key(d)]["loan"] += float(p["amount"])
                loan_interest += float(p.get("interest") or 0)
            if p.get("transaction_id"):
                loan_tx.add(p["transaction_id"])

    txs = db.scalars(select(Transaction).join(Account).where(
        account_clause(Account, "personal"), Transaction.duplicate_of.is_(None), Transaction.moved_to.is_(None),
        Transaction.has_parts.isnot(True),
        Transaction.amount < 0, Transaction.posted >= start))
    for t in txs:
        if t.id in loan_tx:
            continue
        k = _kind(t)
        if t.category_id in payment_cats and not ov:
            k = "loan"
        elif t.category_id in chosen:
            k = k or "other"
        elif k != "insurance":
            continue
        if k == "insurance" and t.category and re.search(r"renter|home|health|life", t.category.name, re.I):
            continue
        amt = float(-t.amount)
        table[key(t.posted)][k] += amt
        items[k].append({"date": t.posted.isoformat(), "name": t.payee or t.description, "amount": amt})

    readings = cfg.get("readings") or []
    vault = _vehicle(db)
    if vault and vault.odometer and not readings:
        readings = [{"date": (vault.odometer_date or today).isoformat(), "miles": vault.odometer}]
    rate = miles_rate(readings)
    totals = {k: round(sum(table[key(m)][k] for m in months), 2) for k, _ in KINDS}
    total = round(sum(totals.values()), 2)
    loan_principal = max(0.0, totals["loan"] - loan_interest) if ov else 0.0
    running = round(total - loan_principal, 2)  # what driving costs you, not counting paying down the loan
    miles_year = round(rate * 365) if rate else None
    first_month = next((m for m in months if sum(table[key(m)].values()) > 0), months[0])
    span = max(1, len([m for m in months if m >= first_month]))

    def kind_span(k: str) -> int:
        """Average a kind over the months since it started (a loan set up 6 months ago isn't spread over 12)."""
        first = next((m for m in months if table[key(m)][k] > 0), None)
        return max(1, len([m for m in months if first and m >= first])) if k == "loan" else span
    return {
        "vehicle": cfg.get("name") or (vault.name if vault else "Your car"),
        "kinds": [{"key": k, "label": lbl, "total": totals[k], "monthly": round(totals[k] / kind_span(k), 2),
                   "recent": sorted(items[k], key=lambda x: x["date"], reverse=True)[:5]} for k, lbl in KINDS if totals[k] > 0],
        "months": [{"month": key(m), "label": m.strftime("%b %Y"), **{k: round(table[key(m)][k], 2) for k, _ in KINDS}} for m in months],
        "total_12": total, "monthly": round(sum(totals[k] / kind_span(k) for k, _ in KINDS), 2), "months_counted": span,
        "loan_interest": round(loan_interest, 2), "loan_principal": round(loan_principal, 2), "running_cost": running,
        "readings": sorted(readings, key=lambda r: r["date"], reverse=True), "miles_per_year": miles_year,
        "per_mile": round(total / (rate * 30.44 * span), 2) if rate else None,
        "running_per_mile": round(running / (rate * 30.44 * span), 2) if rate else None,
        "categories": [{"id": c.id, "name": c.name, "on": c.id in chosen} for c in cats if c.kind == "expense"],
        "has_loan": bool(ov), "loan_balance": round(float(ov["totals"]["balance"]), 2) if ov else None,
    }


def _vehicle(db: Session) -> VaultEntry | None:
    return db.scalar(select(VaultEntry).where(VaultEntry.kind.ilike("vehicle%")).order_by(VaultEntry.id))


def add_reading(db: Session, miles: int, on: date | None = None) -> dict:
    on = on or date.today()
    cfg = _cfg(db)
    rs = [r for r in cfg.get("readings") or [] if r["date"] != on.isoformat()]
    rs.append({"date": on.isoformat(), "miles": int(miles)})
    cfg["readings"] = sorted(rs, key=lambda r: r["date"])[-60:]
    _save(db, cfg)
    v = _vehicle(db)  # keep the Home info vehicle (and mileage-based upkeep) in step
    if v is not None and (v.odometer_date is None or on >= v.odometer_date):
        v.odometer, v.odometer_date = int(miles), on
        db.commit()
    return summary(db)


def remove_reading(db: Session, on: str) -> dict:
    cfg = _cfg(db)
    cfg["readings"] = [r for r in cfg.get("readings") or [] if r["date"] != on]
    _save(db, cfg)
    return summary(db)


def settings(db: Session, body: dict) -> dict:
    cfg = _cfg(db)
    if "name" in body:
        cfg["name"] = str(body["name"]).strip()[:80]
    if "categories" in body:
        cfg["categories"] = [int(i) for i in body["categories"]]
    _save(db, cfg)
    return summary(db)
