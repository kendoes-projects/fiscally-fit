"""Monthly statement: one page per month that sums up how it went - income, spending by category, budgets kept,
net worth and debt change, unusual charges, set-asides - plus a simple health score.

The health score is Fiscally Fit's own rule of thumb (0-100 from five parts you can see), not a validated financial
measure. Parts with no data are left out and the score is scaled to the parts that are there."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from .access import account_clause
from .models import Account, BalanceSnapshot
from .stats import ZERO, account_value, add_months, book_transactions, classify, summarize


def _f(x) -> float:
    return float(round(Decimal(x), 2))


def _balances_at(db: Session, book: str, day: date) -> dict:
    """cash / credit / loans / investments as of a day, from the daily balance snapshots."""
    accts = list(db.scalars(select(Account).where(account_clause(Account, book), Account.hidden.is_(False))))
    out = {"cash": ZERO, "credit": ZERO, "loans": ZERO, "investments": ZERO, "known": 0, "accounts": len(accts)}
    for a in accts:
        snap = db.scalar(select(BalanceSnapshot).where(BalanceSnapshot.account_id == a.id, BalanceSnapshot.date <= day)
                         .order_by(BalanceSnapshot.date.desc()).limit(1))
        if snap is None:
            continue
        out["known"] += 1
        key = {"investment": "investments", "credit": "credit", "loan": "loans"}.get(a.type, "cash")
        out[key] += account_value(a.type, snap.balance)
    out["net"] = out["cash"] + out["investments"] + out["credit"] + out["loans"]
    return out


def _score(parts: list[dict]) -> dict:
    have = [p for p in parts if p["points"] is not None]
    if not have:
        return {"score": None, "parts": parts, "partial": True}
    got = sum(p["points"] for p in have)
    out_of = sum(p["max"] for p in have)
    return {"score": round(got / out_of * 100), "parts": parts, "partial": len(have) < len(parts)}


def personal(db: Session, month: date) -> dict:
    start, end = month, add_months(month, 1)
    cur = summarize(db, "personal", start, end)
    prev = summarize(db, "personal", add_months(start, -1), start)
    # a usual month = average of the three before this one
    usual: dict[str, Decimal] = defaultdict(lambda: ZERO)
    spend3, inc3 = ZERO, ZERO
    for i in (1, 2, 3):
        m = add_months(start, -i)
        for t in book_transactions(db, "personal", m, add_months(m, 1)):
            k = classify(t, "personal")
            if k == "expense":
                usual[t.category.name if t.category else "Uncategorized"] += -t.amount / 3
                spend3 += -t.amount / 3
            elif k == "income":
                inc3 += t.amount / 3
    cats = [{"name": c["name"], "color": c.get("color"), "amount": c["amount"],
             "previous": prev and next((p["amount"] for p in prev["by_category"] if p["name"] == c["name"]), 0.0),
             "usual": _f(usual.get(c["name"], ZERO))} for c in cur["by_category"]]
    # budgets
    from .budgets import history
    h = history(db, "personal", 13, today=min(end - timedelta(days=1), date.today()))
    key = start.strftime("%Y-%m")
    idx = next((i for i, m in enumerate(h["months"]) if m["month"] == key), None)
    budgets = []
    if idx is not None:
        for r in h["budgets"]:
            c = r["cells"][idx]
            if r["category_id"] is not None and c["limit"]:
                budgets.append({"name": r["name"], "limit": c["limit"], "spent": c["spent"], "kept": c["kept"],
                                "estimated": c.get("estimated", False)})
    kept = sum(1 for b in budgets if b["kept"])
    # balances
    month_end = min(end - timedelta(days=1), date.today())
    b_end, b_start = _balances_at(db, "personal", month_end), _balances_at(db, "personal", start - timedelta(days=1))
    card_debt = -b_end["credit"]
    # unusual charges that month
    from .anomalies import find
    odd = [f for f in find(db, "personal", today=month_end, include_ok=True) if f["posted"][:7] == key]
    # set-asides
    try:
        from .set_asides import listing
        sa = listing(db, "personal", month_end)["items"]
    except Exception:  # noqa: BLE001
        sa = []
    income, _spending = Decimal(str(cur["income"])), Decimal(str(cur["spending"]))
    rate = cur["savings_rate"]
    # ---- health score: five parts, each with what it measured ----
    parts = []
    parts.append({"name": "Savings rate", "max": 25, "value": f"{rate:.0f}%" if rate is not None else "no income",
                  "points": None if rate is None else round(max(0, min(25, rate / 20 * 25)), 1),
                  "goal": "20% or more of income kept"})
    parts.append({"name": "Budgets kept", "max": 20, "value": f"{kept} of {len(budgets)}" if budgets else "no budgets",
                  "points": round(kept / len(budgets) * 20, 1) if budgets else None, "goal": "every budget under its limit"})
    cushion = (b_end["cash"] / spend3) if spend3 > 0 and b_end["known"] else None
    parts.append({"name": "Cash cushion", "max": 20,
                  "value": f"{cushion:.1f} months of spending" if cushion is not None else "no balance history",
                  "points": round(float(min(Decimal(3), max(ZERO, cushion))) / 3 * 20, 1) if cushion is not None else None,
                  "goal": "3 months of spending in cash"})
    inc_ref = inc3 if inc3 > 0 else income
    debt_ratio = (card_debt / inc_ref) if inc_ref > 0 and b_end["known"] else None
    parts.append({"name": "Card balances", "max": 20,
                  "value": f"${card_debt:,.0f} ({debt_ratio * 100:.0f}% of a month's income)" if debt_ratio is not None else "no balance history",
                  "points": round(float(max(ZERO, 1 - min(Decimal(1), max(ZERO, debt_ratio)))) * 20, 1) if debt_ratio is not None else None,
                  "goal": "cards paid off each month"})
    on = sum(1 for s in sa if s.get("on_track"))
    parts.append({"name": "Set-asides on track", "max": 15, "value": f"{on} of {len(sa)}" if sa else "none set up",
                  "points": round(on / len(sa) * 15, 1) if sa else None, "goal": "every yearly cost on track"})
    return {
        "book": "personal", "month": key, "label": start.strftime("%B %Y"), "complete": end <= date.today(),
        "income": cur["income"], "spending": cur["spending"], "net": cur["net"], "savings_rate": rate,
        "previous": {"income": prev["income"], "spending": prev["spending"], "savings_rate": prev["savings_rate"]},
        "usual": {"income": _f(inc3), "spending": _f(spend3)},
        "categories": cats, "merchants": cur.get("top_merchants") or cur.get("merchants") or [],
        "budgets": budgets, "budgets_kept": kept,
        "balances": {"known": b_end["known"], "accounts": b_end["accounts"],
                     "net_worth": _f(b_end["net"]) if b_end["known"] else None,
                     "net_worth_change": _f(b_end["net"] - b_start["net"]) if b_end["known"] and b_start["known"] else None,
                     "cash": _f(b_end["cash"]), "card_debt": _f(card_debt), "loans": _f(-b_end["loans"]),
                     "debt_change": _f((-b_end["credit"] - b_end["loans"]) - (-b_start["credit"] - b_start["loans"]))
                     if b_start["known"] else None},
        "unusual": odd[:10], "set_asides": {"count": len(sa), "on_track": on},
        "uncategorized": cur.get("uncategorized", 0),
        "health": _score(parts),
    }


def house(db: Session, month: date) -> dict:
    from . import house as house_mod
    from .sheet_check import check
    s = house_mod.month_summary(db, month.year, month.month)
    key = month.strftime("%Y-%m")
    try:
        found = [f for f in check(db, month.year)["findings"] if f["month"] == key and f["kind"] != "spike"]
    except Exception:  # noqa: BLE001
        found = []
    return {"book": "house", "month": key, "label": month.strftime("%B %Y"), "complete": add_months(month, 1) <= date.today(),
            "summary": s, "double_count_findings": len(found)}


def build(db: Session, book: str, month: date) -> dict:
    month = month.replace(day=1)
    return house(db, month) if book == "house" else personal(db, month)
