"""What-if scenarios: change something (income, a cost, a one-off purchase, extra debt payments) and see the next
two or three years of cash and debt next to how things look if nothing changes.

Starting point (the "as things are" line), from your own data:
  income and spending: average of the last three full months (spending already includes debt payments made from
  card/loan payments are transfers, so spending here is real spending)
  debts: each card and loan with its balance, APR and usual payment (from Principal vs interest)
  cash: checking + savings balances today
Each month: cash += income - spending - debt payments; each debt grows by its APR and shrinks by its payment.
When a debt is paid off its payment goes to the next debt (highest APR first) if 'roll over' is on, else to cash."""
import json
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import settings_store
from .access import account_clause
from .models import Account
from .stats import add_months, book_transactions, classify

KINDS = ("income", "spend", "one_time", "extra_debt", "new_debt")


def baseline(db: Session, today: date | None = None) -> dict:
    today = today or date.today()
    this = today.replace(day=1)
    inc = spend = 0.0
    by_cat: dict[str, float] = {}
    for t in book_transactions(db, "personal", add_months(this, -3), this):
        k = classify(t, "personal")
        if k == "income":
            inc += float(t.amount)
        elif k == "expense":
            spend += float(-t.amount)
            n = t.category.name if t.category else "Uncategorized"
            by_cat[n] = by_cat.get(n, 0.0) + float(-t.amount) / 3
    from .debt_growth import build
    dg = build(db, 6, today)
    debts = []
    for d in dg["debts"]:
        if d["balance"] <= 0.5:
            continue
        pay = (d["outlook"] or {}).get("payment") or 0.0
        if not pay and d["type"] == "credit":
            pay = d["balance"]  # no payment history: assume the card is paid in full each month
        debts.append({"id": d["id"], "name": d["name"], "type": d["type"], "balance": d["balance"], "apr": d["apr"] or 0.0,
                      "payment": round(pay, 2), "assumed": not (d["outlook"] or {}).get("payment")})
    cash = sum(float(a.balance or 0) for a in db.scalars(select(Account).where(
        account_clause(Account, "personal"), Account.hidden.is_(False), Account.type.in_(("checking", "savings")))))
    return {"income": round(inc / 3, 2), "spending": round(spend / 3, 2), "categories": dict(sorted(by_cat.items(), key=lambda kv: -kv[1])[:20]),
            "debts": debts, "cash": round(cash, 2), "debt_payments": round(sum(d["payment"] for d in debts), 2)}


def _clean(items: list) -> list[dict]:
    out = []
    for it in items or []:
        k = it.get("kind")
        if k not in KINDS:
            continue
        try:
            amt = float(it.get("amount") or 0)
            start = max(0, int(it.get("start") or 0))
            months = int(it["months"]) if it.get("months") not in (None, "") else None
        except (TypeError, ValueError):
            raise ValueError("Amounts and months should be numbers") from None
        out.append({"kind": k, "label": str(it.get("label") or "")[:60], "amount": amt, "start": start, "months": months,
                    "pct": bool(it.get("pct")), "apr": float(it.get("apr") or 0), "category": it.get("category")})
    return out


def run(db: Session, items: list, months: int = 24, rollover: bool = True, today: date | None = None) -> dict:
    today = today or date.today()
    base = baseline(db, today)
    items = _clean(items)

    def simulate(its: list[dict]) -> dict:
        cash = base["cash"]
        debts = [dict(d) for d in base["debts"]]
        series, interest_total, debt_free = [], 0.0, None
        for m in range(1, months + 1):
            active = [i for i in its if i["start"] < m and (i["months"] is None or m <= i["start"] + i["months"])]
            income = base["income"] + sum(i["amount"] for i in active if i["kind"] == "income")
            spend = base["spending"]
            for i in active:
                if i["kind"] == "spend":
                    if i["pct"]:
                        basis = base["categories"].get(i["category"], 0.0) if i["category"] else base["spending"]
                        spend += basis * i["amount"] / 100
                    else:
                        spend += i["amount"]
            one = sum(i["amount"] for i in its if i["kind"] == "one_time" and i["start"] + 1 == m)
            for i in its:  # a new loan or card balance starts in its month
                if i["kind"] == "new_debt" and i["start"] + 1 == m:
                    debts.append({"id": -len(debts) - 1, "name": i["label"] or "New debt", "balance": i["amount"], "apr": i["apr"],
                                  "payment": float(i.get("months") and i["amount"] / i["months"] or 0) or i["amount"] * 0.03})
            extra = sum(i["amount"] for i in active if i["kind"] == "extra_debt")
            freed = 0.0
            paid = 0.0
            for d in debts:
                if d["balance"] <= 0.005:
                    # a paid-off debt's regular payment can go to the next one (not a card we just assumed is paid in full)
                    freed += d["payment"] if rollover and not d.get("assumed") else 0.0
                    continue
                it = d["balance"] * d["apr"] / 100 / 12
                interest_total += it
                pay = min(d["payment"], d["balance"] + it)
                d["balance"] = d["balance"] + it - pay
                paid += pay
            pool = extra + freed
            for d in sorted([d for d in debts if d["balance"] > 0.005], key=lambda d: -d["apr"]):
                if pool <= 0:
                    break
                x = min(pool, d["balance"])
                d["balance"] -= x
                pool -= x
                paid += x
            # whatever extra money had no debt left to go to stays as cash
            cash += income - spend - one - paid + (pool if pool > 0 and rollover else 0.0) - (freed if not rollover else 0)
            total = sum(max(0.0, d["balance"]) for d in debts)
            if debt_free is None and total < 1 and base["debts"]:
                debt_free = m
            mo = add_months(today.replace(day=1), m)
            series.append({"month": mo.strftime("%Y-%m"), "label": mo.strftime("%b %y"), "cash": round(cash, 2), "debt": round(total, 2),
                           "net": round(cash - total, 2)})
        return {"series": series, "interest": round(interest_total, 2), "debt_free_month": debt_free,
                "debt_free": add_months(today.replace(day=1), debt_free).strftime("%Y-%m") if debt_free else None}

    a, b = simulate([]), simulate(items)
    last_a, last_b = a["series"][-1], b["series"][-1]
    return {"baseline": base, "items": items, "months": months, "as_is": a, "scenario": b,
            "difference": {"cash": round(last_b["cash"] - last_a["cash"], 2), "debt": round(last_b["debt"] - last_a["debt"], 2),
                           "net": round(last_b["net"] - last_a["net"], 2), "interest": round(b["interest"] - a["interest"], 2)}}


def saved(db: Session) -> list[dict]:
    try:
        return json.loads(settings_store.get(db, "scenarios") or "[]")
    except ValueError:
        return []


def save(db: Session, name: str, items: list, sid: int | None = None) -> list[dict]:
    rows = saved(db)
    items = _clean(items)
    if sid is not None and any(r["id"] == sid for r in rows):
        for r in rows:
            if r["id"] == sid:
                r.update({"name": name[:60] or r["name"], "items": items})
    else:
        rows.append({"id": max((r["id"] for r in rows), default=0) + 1, "name": name[:60] or "What if", "items": items,
                     "made": date.today().isoformat()})
    settings_store.put(db, "scenarios", json.dumps(rows[-30:]))
    db.commit()
    return rows


def delete(db: Session, sid: int) -> list[dict]:
    rows = [r for r in saved(db) if r["id"] != sid]
    settings_store.put(db, "scenarios", json.dumps(rows))
    db.commit()
    return rows
