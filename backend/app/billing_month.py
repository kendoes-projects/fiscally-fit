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


def slot(t: Transaction) -> str:
    """Which spreadsheet cell of its category and month a transaction is in: the person who put money in,
    or for a bill the split (custom splits sit in the shared row)."""
    if t.category is not None and t.category.kind == "contribution":
        return t.contributor or ""
    return t.split if t.split in ("a", "b") else "shared"


def locked_out(db: Session, txs: list[Transaction]) -> set[int]:
    """Ids of bank/imported charges in a locked cell: they don't count, the typed amount does."""
    from .models import CellLock
    locks = {(lk.month, lk.category_id, lk.slot) for lk in db.scalars(select(CellLock))}
    if not locks:
        return set()
    return {t.id for t in txs if t.source not in LEDGER_SOURCES and (month_of(t), t.category_id, slot(t)) in locks}


def house_txs(db: Session, start: date, end: date, extra=(), keep_locked: bool = False) -> list[Transaction]:
    """House transactions that belong to months start..end (end exclusive), by the month they're for.
    Purchases the bank still has pending count too. Charges in a locked spreadsheet cell are left out unless keep_locked."""
    rows = db.scalars(select(Transaction).join(Account).where(
        Account.book == "house", Account.hidden.is_(False),
        Transaction.duplicate_of.is_(None), Transaction.has_parts.isnot(True), Transaction.posted >= start - timedelta(days=45),
        Transaction.posted < end + timedelta(days=45), *extra))
    txs = [t for t in rows if start <= month_of(t) < end]
    if keep_locked:
        return txs
    out = locked_out(db, txs)
    return [t for t in txs if t.id not in out]
