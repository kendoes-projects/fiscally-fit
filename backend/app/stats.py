import calendar
import math
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session

from .access import account_clause, has_house
from .models import Account, BalanceSnapshot, Transaction

ZERO = Decimal("0")


def f(x) -> float:
    return float(round(Decimal(x), 2))


def add_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    y = d.year + m // 12
    m = m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def period_bounds(period: str, anchor: date) -> tuple[date, date]:
    """Inclusive start, exclusive end."""
    if period == "week":
        start = anchor - timedelta(days=anchor.weekday())
        return start, start + timedelta(days=7)
    if period == "year":
        return date(anchor.year, 1, 1), date(anchor.year + 1, 1, 1)
    start = anchor.replace(day=1)
    return start, add_months(start, 1)


def book_transactions(db: Session, book: str, start: date, end: date) -> list[Transaction]:
    """What counts from start to end (exclusive). House over whole months goes by the month each bill is for, like the
    spreadsheet, so every House page adds up the same; other House ranges go by the day it was paid. House counts
    pending purchases, Personal waits until they post."""
    if book == "house":
        from .billing_month import house_txs, locked_out
        if not has_house():
            return []
        if start.day == end.day == 1:
            return house_txs(db, start, end)
    q = (select(Transaction).join(Account)
         .where(account_clause(Account, book), Account.hidden.is_(False), Transaction.duplicate_of.is_(None),
                Transaction.has_parts.isnot(True),  # a split charge counts through its parts
                Transaction.posted >= start, Transaction.posted < end))
    if book != "house":
        return list(db.scalars(q.where(Transaction.pending.is_(False))))
    txs = list(db.scalars(q))
    out = locked_out(db, txs)
    return [t for t in txs if t.id not in out]


def month_for(tx: Transaction, book: str) -> date:
    """The month (its first day) a transaction counts in."""
    if book == "house":
        from .billing_month import month_of
        return month_of(tx)
    return tx.posted.replace(day=1)


def classify(tx: Transaction, book: str) -> str:
    """expense | income | transfer | contribution | uncategorized_out | uncategorized_in"""
    if tx.category:
        return tx.category.kind
    if tx.amount < 0:
        return "expense"  # uncategorized spending still counts as spending
    return "income" if book == "personal" else "contribution"


def summarize(db: Session, book: str, start: date, end: date, until: date | None = None) -> dict:
    """until: only what was paid before that day (to compare with the same point last time)."""
    txs = [t for t in book_transactions(db, book, start, end) if until is None or t.posted < until]
    spend = income = ZERO
    by_cat: dict[str, dict] = {}
    merchants: dict[str, Decimal] = defaultdict(lambda: ZERO)
    daily: dict[date, Decimal] = defaultdict(lambda: ZERO)
    spend_amounts: list[Decimal] = []
    uncategorized = 0
    for tx in txs:
        kind = classify(tx, book)
        if tx.category is None:
            uncategorized += 1
        if kind == "expense":
            cost = -tx.amount
            spend += cost
            name = tx.category.name if tx.category else "Uncategorized"
            color = tx.category.color if tx.category else "#8E8E93"
            entry = by_cat.setdefault(name, {"name": name, "color": color, "amount": ZERO, "count": 0})
            entry["amount"] += cost
            entry["count"] += 1
            merchants[tx.payee or tx.description] += cost
            daily[tx.posted] += cost
            if cost > 0:
                spend_amounts.append(cost)
        elif kind == "income":
            income += tx.amount
    last_day = min(end, date.today() + timedelta(days=1))
    days = max((last_day - start).days, 1)
    day_values = [daily.get(start + timedelta(days=i), ZERO) for i in range(days)]
    cats = sorted(by_cat.values(), key=lambda c: c["amount"], reverse=True)
    return {
        "start": start.isoformat(), "end": (end - timedelta(days=1)).isoformat(),
        "spending": f(spend), "income": f(income), "net": f(income - spend),
        "savings_rate": round(float((income - spend) / income * 100), 1) if income > 0 else None,
        "median_daily_spend": f(median(day_values)) if day_values else 0.0,
        "average_daily_spend": f(spend / days),
        "median_transaction": f(median(spend_amounts)) if spend_amounts else 0.0,
        "transaction_count": len(txs), "uncategorized": uncategorized,
        "by_category": [{**c, "amount": f(c["amount"])} for c in cats],
        "top_merchants": [{"name": k, "amount": f(v)} for k, v in
                          sorted(merchants.items(), key=lambda kv: kv[1], reverse=True)[:5]],
    }


def period_stats(db: Session, book: str, period: str, anchor: date) -> dict:
    start, end = period_bounds(period, anchor)
    cur = summarize(db, book, start, end)
    if period == "week":
        pstart, pend = start - timedelta(days=7), start
    elif period == "year":
        pstart, pend = date(start.year - 1, 1, 1), start
    else:
        pstart, pend = add_months(start, -1), start
    prev = summarize(db, book, pstart, pend)
    cur["previous"] = {"spending": prev["spending"], "income": prev["income"],
                       "by_category": {c["name"]: c["amount"] for c in prev["by_category"]}}
    today = date.today()
    if start <= today < end:  # period still running: also compare with the same point last time (fair mid-month)
        cut = min(pstart + (today - start) + timedelta(days=1), pend)
        cur["previous"]["to_date"] = summarize(db, book, pstart, pend, until=cut)["spending"]
    cur["period"] = period
    if book == "personal":
        first = add_months(anchor.replace(day=1), -5)
        inc: dict[date, Decimal] = defaultdict(lambda: ZERO)
        out: dict[date, Decimal] = defaultdict(lambda: ZERO)
        for tx in book_transactions(db, book, first, add_months(anchor.replace(day=1), 1)):
            m, kind = tx.posted.replace(day=1), classify(tx, book)
            if kind == "income":
                inc[m] += tx.amount
            elif kind == "expense":
                out[m] += -tx.amount
        trend = []
        for i in range(6):
            ms = add_months(first, i)
            rate = round(float((inc[ms] - out[ms]) / inc[ms] * 100), 1) if inc[ms] > 0 else None
            trend.append({"label": ms.strftime("%b"), "rate": rate})
        cur["savings_trend"] = trend
    else:
        joint = [a for a in db.scalars(select(Account).where(Account.book == "house", Account.hidden.is_(False)))
                 if a.type in ("checking", "savings")]
        cur["joint_balance"] = f(sum((a.balance or ZERO for a in joint), ZERO))
        cur["kept"] = f(sum((t.amount for t in book_transactions(db, book, start, end)
                             if classify(t, book) == "contribution"), ZERO) - Decimal(str(cur["spending"])))
    return cur


def series(db: Session, book: str, granularity: str = "month", count: int = 12, anchor: date | None = None) -> list[dict]:
    anchor = anchor or date.today()
    out = []
    for i in range(count - 1, -1, -1):
        if granularity == "week":
            s, e = period_bounds("week", anchor - timedelta(days=7 * i))
            label = s.strftime("%b %d")
        else:
            s, e = period_bounds("month", add_months(anchor.replace(day=1), -i))
            label = s.strftime("%b %Y")
        txs = book_transactions(db, book, s, e)
        spend = sum((-t.amount for t in txs if classify(t, book) == "expense"), ZERO)
        income = sum((t.amount for t in txs if classify(t, book) == "income"), ZERO)
        out.append({"label": label, "start": s.isoformat(), "spending": f(spend), "income": f(income)})
    return out


LIABILITY_TYPES = ("credit", "loan")


def account_value(acct_type: str, balance: Decimal) -> Decimal:
    return -abs(balance) if acct_type in LIABILITY_TYPES else balance


def net_worth(db: Session, months: int = 12) -> dict:
    accts = list(db.scalars(select(Account).where(account_clause(Account, "personal"), Account.hidden.is_(False))))
    groups = {"cash": ZERO, "investments": ZERO, "credit": ZERO, "loans": ZERO}
    for a in accts:
        v = account_value(a.type, a.balance or ZERO)
        key = {"investment": "investments", "credit": "credit", "loan": "loans"}.get(a.type, "cash")
        groups[key] += v
    total = sum(groups.values(), ZERO)
    snaps: dict[int, list[BalanceSnapshot]] = defaultdict(list)
    ids = [a.id for a in accts]
    if ids:
        for s in db.scalars(select(BalanceSnapshot).where(BalanceSnapshot.account_id.in_(ids)).order_by(BalanceSnapshot.date)):
            snaps[s.account_id].append(s)
    points = []
    today = date.today()
    for i in range(months - 1, -1, -1):
        first_next = add_months(today.replace(day=1), -i + 1)
        point_day = min(first_next - timedelta(days=1), today)
        value, has = ZERO, False
        for a in accts:
            latest = None
            for s in snaps.get(a.id, []):
                if s.date <= point_day:
                    latest = s
                else:
                    break
            if latest is not None:
                value += account_value(a.type, latest.balance)
                has = True
        if point_day == today:  # today is the total itself, including accounts without a saved balance history
            value, has = total, bool(accts)
        points.append({"label": point_day.strftime("%b %Y"), "date": point_day.isoformat(),
                       "value": f(value) if has else None})
    return {"total": f(total), **{k: f(v) for k, v in groups.items()}, "series": points}


def loan_info(a: Account) -> dict:
    bal = abs(a.balance or ZERO)
    info = {"id": a.id, "name": a.label, "balance": f(bal),
            "interest_rate": float(a.interest_rate) if a.interest_rate is not None else None,
            "monthly_payment": f(a.monthly_payment) if a.monthly_payment else None,
            "original_principal": f(a.original_principal) if a.original_principal else None,
            "paid_pct": None, "months_left": None, "payoff": None}
    if a.original_principal:
        info["paid_pct"] = round(max(0.0, min(1.0, 1 - float(bal) / float(a.original_principal))) * 100, 1)
    if a.monthly_payment and a.monthly_payment > 0 and bal > 0:
        p, b = float(a.monthly_payment), float(bal)
        r = float(a.interest_rate or 0) / 100 / 12
        if r == 0:
            n = math.ceil(b / p)
        elif p <= r * b:
            n = None
        else:
            n = math.ceil(-math.log(1 - r * b / p) / math.log(1 + r))
        if n is not None:
            info["months_left"] = n
            info["payoff"] = add_months(date.today().replace(day=1), n).strftime("%b %Y")
    return info
