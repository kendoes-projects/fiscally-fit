"""Which month a payment belongs to.

A bill paid on Aug 1 is usually July's bill. A category can say "payments on the 1st-5th count for the month before",
and any single payment can be pinned to a month. Typed-in spreadsheet rows always stay where they were typed."""
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Account, Transaction
from .stats import add_months

LEDGER_SOURCES = ("import", "grid")  # typed or imported spreadsheet values stay in their month


def month_of(t: Transaction) -> date:
    if t.for_month:
        return t.for_month.replace(day=1)
    first = t.posted.replace(day=1)
    cat = t.category
    if cat is not None and cat.early_days and t.posted.day <= cat.early_days and t.source not in LEDGER_SOURCES \
            and t.amount < 0:
        return add_months(first, -1)
    return first


def house_txs(db: Session, start: date, end: date, extra=()) -> list[Transaction]:
    """House transactions that belong to months start..end (end exclusive), by the month they're for."""
    rows = db.scalars(select(Transaction).join(Account).where(
        Account.book == "house", Account.hidden.is_(False), Transaction.pending.is_(False),
        Transaction.duplicate_of.is_(None), Transaction.has_parts.isnot(True), Transaction.posted >= start - timedelta(days=45),
        Transaction.posted < end + timedelta(days=45), *extra))
    return [t for t in rows if start <= month_of(t) < end]
