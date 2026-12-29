"""Review inbox, the weekly wrap-up, and the cash-flow diagram data."""
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session

from .access import account_clause
from .autocat import LOW_CONFIDENCE, _payee_key
from .models import Account, Category, Transaction
from .stats import book_transactions, classify, f

ZERO = Decimal("0")


def _base(book: str):
    return (select(Transaction).join(Account).where(account_clause(Account, book), Account.hidden.is_(False),
                                                     Transaction.duplicate_of.is_(None)))


def _priority(t: Transaction) -> int:
    if t.category_id is None:
        return 0
    if t.cat_source == "ai" and t.cat_confidence is not None and float(t.cat_confidence) < LOW_CONFIDENCE:
        return 1
    return 2


def waiting(db: Session, book: str) -> list[Transaction]:
    """Transactions waiting for review: anything uncategorized or shaky first, then newest."""
    txs = list(db.scalars(_base(book).where(Transaction.reviewed.is_(False))))
    return sorted(txs, key=lambda t: (_priority(t), -t.posted.toordinal(), -t.id))


def count(db: Session, book: str) -> int:
    from sqlalchemy import func
    return db.scalar(_base(book).where(Transaction.reviewed.is_(False)).with_only_columns(func.count(Transaction.id))) or 0


def accept(db: Session, book: str, ids: list[int]) -> list[int]:
    """Mark these as reviewed; returns the ids that changed (so the action can be undone)."""
    done = []
    for t in db.scalars(_base(book).where(Transaction.id.in_(ids or [-1]), Transaction.reviewed.is_(False))):
        t.reviewed = True
        done.append(t.id)
    db.commit()
    return done


def mark_all(db: Session, book: str, start: date | None = None, end: date | None = None) -> list[int]:
    q = _base(book).where(Transaction.reviewed.is_(False))
    if start:
        q = q.where(Transaction.posted >= start)
    if end:
        q = q.where(Transaction.posted < end)
    done = []
    for t in db.scalars(q):
        t.reviewed = True
        done.append(t.id)
    db.commit()
    return done


def unaccept(db: Session, book: str, ids: list[int]) -> int:
    """Undo: put these back in the Review inbox."""
    n = 0
    for t in db.scalars(_base(book).where(Transaction.id.in_(ids or [-1]))):
        t.reviewed = False
        n += 1
    db.commit()
    return n


def same_payee(db: Session, t: Transaction) -> list[Transaction]:
    """Other transactions from this payee (in the same book, and the same person's accounts) with a different category."""
    from sqlalchemy import func, or_

    book = t.account.book
    key = _payee_key(t)
    q = _base(book).where(Transaction.id != t.id, Transaction.category_manual.is_not(True),
                          (Transaction.amount < 0) if t.amount < 0 else (Transaction.amount >= 0),
                          or_(func.lower(Transaction.payee) == key, func.lower(Transaction.description) == key))
    if book == "personal":
        q = q.where(Account.owner_id == t.account.owner_id)
    return [o for o in db.scalars(q) if _payee_key(o) == key and o.category_id != t.category_id]


def apply_payee(db: Session, t: Transaction) -> int:
    others = same_payee(db, t)
    for o in others:
        o.category_id, o.category_manual, o.cat_source = t.category_id, True, "manual"
    db.commit()
    return len(others)


# ---------- weekly wrap-up ----------

def week_bounds(today: date) -> tuple[date, date]:
    """Monday to Sunday of the week containing today (end is exclusive)."""
    start = today - timedelta(days=today.weekday())
    return start, start + timedelta(days=7)


def _spend_income(txs: list[Transaction], book: str) -> tuple[Decimal, Decimal]:
    spend = income = ZERO
    for t in txs:
        k = classify(t, book)
        if k == "expense":
            spend += -t.amount
        elif k in ("income", "contribution"):
            income += t.amount
    return spend, income


def rate(income: Decimal, spend: Decimal) -> float | None:
    return round(float((income - spend) / income * 100), 1) if income > 0 else None


def week_wrap(db: Session, book: str, today: date | None = None, large: float = 250) -> dict:
    from . import budgets, duplicates, recurring

    today = today or date.today()
    start, end = week_bounds(today)
    txs = book_transactions(db, book, start, end)
    spend, income = _spend_income(txs, book)
    prior = []
    for i in range(1, 13):
        s = start - timedelta(days=7 * i)
        prior.append(_spend_income(book_transactions(db, book, s, s + timedelta(days=7)), book)[0])
    typical = median(prior) if any(prior) else None
    big = sorted((t for t in txs if classify(t, book) == "expense" and -t.amount >= Decimal(str(large))),
                 key=lambda t: t.amount)
    found = [r for r in recurring.detect(db, book, today) if r.get("source") != "manual"]
    new_subs = [r for r in found if r.get("kind") == "subscription"
                and (r.get("occurrences") or 99) <= 2 and (r.get("last_date") or "") >= start.isoformat()]
    raised = [r for r in found if r.get("increased") and (r.get("last_date") or "") >= start.isoformat()]
    wait = [t for t in waiting(db, book)]
    return {
        "start": start.isoformat(), "end": (end - timedelta(days=1)).isoformat(), "book": book,
        "spent": f(spend), "income": f(income), "savings_rate": rate(income, spend) if book == "personal" else None,
        "typical_week": f(typical) if typical is not None else None,
        "budgets": [budgets.status(db, b, today) for b in budgets.visible(db, book)],
        "to_review": len(wait), "shaky": sum(1 for t in wait if _priority(t) < 2),
        "large": [{"id": t.id, "payee": t.payee or t.description, "amount": f(-t.amount), "posted": t.posted.isoformat()}
                  for t in big[:8]],
        "new_subscriptions": [{"name": r["name"], "amount": r["amount"], "frequency": r["frequency"]} for r in new_subs],
        "price_increases": [{"name": r["name"], "amount": r["last_amount"], "was": r["previous_amount"]} for r in raised],
        "duplicates": len(duplicates.find_duplicates(db, book)),
    }


# ---------- cash flow (Sankey) ----------

def cashflow(db: Session, book: str, start: date, end: date) -> dict:
    from .house import people

    txs = book_transactions(db, book, start, end)
    sources: dict[str, Decimal] = defaultdict(lambda: ZERO)
    cats: dict[tuple[str, str], Decimal] = defaultdict(lambda: ZERO)
    colors: dict[str, str] = {}
    for t in txs:
        k = classify(t, book)
        if k == "income" or k == "contribution":
            if book == "house":
                name = people().get(t.contributor or "", "Other deposits")
            else:
                name = t.category.name if t.category else "Other income"
            sources[name] += t.amount
        elif k == "expense":
            c: Category | None = t.category
            name = c.name if c else "Uncategorized"
            group = (c.group_name if c and c.group_name else "Other")
            cats[(group, name)] += -t.amount
            colors[name] = c.color if c else "#8E8E93"
    income, spend = sum(sources.values(), ZERO), sum(cats.values(), ZERO)  # the same totals the dashboard shows
    # A category whose refunds outweigh its spending is drawn as money coming in rather than backwards.
    for (_, name), v in cats.items():
        if v < 0:
            sources[f"{name} refund"] += -v
    cats = {k: v for k, v in cats.items() if v > 0}
    sources = {k: v for k, v in sources.items() if v > 0}
    nodes, links = [], []

    def node(name: str, color: str, kind: str) -> int:
        nodes.append({"name": name, "color": color, "kind": kind})
        return len(nodes) - 1

    hub = None
    if sources or cats:
        src_ids = [(node(n, "#30D158", "source"), v) for n, v in sorted(sources.items(), key=lambda kv: -kv[1]) if v > 0]
        hub = node("Income", "#0091FF", "hub")
        for i, v in src_ids:
            links.append({"source": i, "target": hub, "value": f(v)})
        if spend > income:
            links.append({"source": node("From savings", "#9BA0AA", "source"), "target": hub, "value": f(spend - income)})
        if income > spend:
            links.append({"source": hub, "target": node("Savings", "#30D158", "savings"), "value": f(income - spend)})
        groups: dict[str, Decimal] = defaultdict(lambda: ZERO)
        for (g, _), v in cats.items():
            groups[g] += v
        gid = {}
        for g, v in sorted(groups.items(), key=lambda kv: -kv[1]):
            if v > 0:
                gid[g] = node(g, "#6D7CFF", "group")
                links.append({"source": hub, "target": gid[g], "value": f(v)})
        for (g, n), v in sorted(cats.items(), key=lambda kv: -kv[1]):
            if v > 0:
                links.append({"source": gid[g], "target": node(n, colors.get(n, "#8E8E93"), "category"), "value": f(v)})
    return {"start": start.isoformat(), "end": (end - timedelta(days=1)).isoformat(), "nodes": nodes, "links": links,
            "income": f(income), "spending": f(spend), "saved": f(income - spend),
            "savings_rate": rate(income, spend) if book == "personal" else None}
