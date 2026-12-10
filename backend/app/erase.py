"""Erase imported history so it can be imported again from scratch.

Only things that came from an import are touched:
- Transactions: rows that came from a CSV import (source "csv"), including copies that were hidden as duplicates of a
  bank charge, their split parts, and duplicate decisions about them. Bank-synced, hand-added and spreadsheet rows stay.
  Accounts the CSV import created are removed too when nothing else is left in them.
- Investment past years: contributions typed in or imported for Growth & returns, and the account values recorded
  before a cut-off date (normally the day the account started syncing), so newer synced history stays.
Every count is shown first ("preview"); nothing is removed until it's confirmed."""
from __future__ import annotations

from datetime import date

from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .access import account_clause
from .models import (
    BANK_SOURCES,
    Account,
    Asset,
    BalanceSnapshot,
    DuplicateDecision,
    Holding,
    InvestmentFlow,
    LoanPayment,
    Receipt,
    Transaction,
)


def _csv_query(db: Session, book: str, account_id: int | None, start: date | None, end: date | None):
    # moved charges stay (hidden): their copy lives on the other side, and a re-import must match them, not re-add them
    q = select(Transaction.id).join(Account).where(account_clause(Account, book), Transaction.source == "csv",
                                                   Transaction.moved_to.is_(None))
    if account_id:
        q = q.where(Transaction.account_id == account_id)
    if start:
        q = q.where(Transaction.posted >= start)
    if end:
        q = q.where(Transaction.posted <= end)
    return q


def csv_summary(db: Session, book: str) -> list[dict]:
    rows = db.execute(select(Account.id, Account.name, func.count(Transaction.id), func.min(Transaction.posted),
                             func.max(Transaction.posted))
                      .join(Transaction, Transaction.account_id == Account.id)
                      .where(account_clause(Account, book), Transaction.source == "csv", Transaction.moved_to.is_(None))
                      .group_by(Account.id, Account.name).order_by(Account.name)).all()
    return [{"account_id": r[0], "account": r[1], "count": r[2], "first": r[3].isoformat(), "last": r[4].isoformat()}
            for r in rows]


def erase_csv(db: Session, book: str, account_id: int | None = None, start: date | None = None,
              end: date | None = None, apply: bool = False) -> dict:
    ids = list(db.scalars(_csv_query(db, book, account_id, start, end)))
    parts = list(db.scalars(select(Transaction.id).where(Transaction.parent_id.in_(ids or [-1])))) if ids else []
    every = ids + [p for p in parts if p not in ids]
    accounts = sorted({a for a in db.scalars(select(Transaction.account_id).where(Transaction.id.in_(ids or [-1])))})
    result = {"transactions": len(ids), "parts": len(every) - len(ids), "accounts_removed": 0}
    if not apply or not every:
        return result
    db.execute(update(Receipt).where(Receipt.transaction_id.in_(every)).values(transaction_id=None))
    db.execute(update(LoanPayment).where(LoanPayment.transaction_id.in_(every)).values(transaction_id=None))
    db.execute(update(Asset).where(Asset.transaction_id.in_(every)).values(transaction_id=None))
    db.execute(update(Transaction).where(Transaction.duplicate_of.in_(every)).values(duplicate_of=None))
    db.execute(update(Transaction).where(Transaction.moved_to.in_(every)).values(moved_to=None))
    db.execute(delete(DuplicateDecision).where(or_(DuplicateDecision.tx_a.in_(every), DuplicateDecision.tx_b.in_(every))))
    db.execute(delete(Transaction).where(Transaction.id.in_(every)))
    # accounts the import created that are now empty (never ones with a bank connection)
    for aid in accounts:
        a = db.get(Account, aid)
        left = db.scalar(select(func.count(Transaction.id)).where(Transaction.account_id == aid))
        if a is not None and a.is_manual and not a.simplefin_id and not left:
            try:
                with db.begin_nested():  # skip it if something else (a loan, a bill…) still points at it
                    db.execute(delete(BalanceSnapshot).where(BalanceSnapshot.account_id == aid))
                    db.delete(a)
                    db.flush()
                result["accounts_removed"] += 1
            except IntegrityError:
                pass
    db.commit()
    return result


def synced_since(db: Session, a: Account) -> date | None:
    """The first day this account has bank-synced transactions (history before it came from imports or typing)."""
    return db.scalar(select(func.min(Transaction.posted)).where(Transaction.account_id == a.id,
                                                                Transaction.source.in_(BANK_SOURCES)))


def growth_summary(db: Session, accounts: list[Account]) -> list[dict]:
    out = []
    for a in accounts:
        cut = synced_since(db, a)
        flows = db.scalar(select(func.count(InvestmentFlow.id)).where(InvestmentFlow.account_id == a.id)) or 0
        snaps = db.scalar(select(func.count(BalanceSnapshot.id)).where(
            BalanceSnapshot.account_id == a.id, *( [BalanceSnapshot.date < cut] if cut else []))) or 0
        if flows or snaps:
            out.append({"account_id": a.id, "account": a.label, "contributions": flows, "values": snaps,
                        "before": cut.isoformat() if cut else None})
    return out


def erase_growth(db: Session, a: Account, before: date | None, apply: bool = False) -> dict:
    """Contributions entered for Growth & returns, and values recorded before `before` (all of them if None)."""
    fq = select(func.count(InvestmentFlow.id)).where(InvestmentFlow.account_id == a.id)
    sq = select(func.count(BalanceSnapshot.id)).where(BalanceSnapshot.account_id == a.id)
    if before:
        fq, sq = fq.where(InvestmentFlow.date < before), sq.where(BalanceSnapshot.date < before)
    result = {"contributions": db.scalar(fq) or 0, "values": db.scalar(sq) or 0}
    if apply:
        fd = delete(InvestmentFlow).where(InvestmentFlow.account_id == a.id)
        sd = delete(BalanceSnapshot).where(BalanceSnapshot.account_id == a.id)
        if before:
            fd, sd = fd.where(InvestmentFlow.date < before), sd.where(BalanceSnapshot.date < before)
        db.execute(fd)
        db.execute(sd)
        db.commit()
    return result


# ---------------------------------------------------------------- erase my whole Personal history

def _my_accounts(db: Session) -> list[Account]:
    return list(db.scalars(select(Account).where(account_clause(Account, "personal"))))


def personal_summary(db: Session) -> dict:
    from .access import owner
    accts = _my_accounts(db)
    ids = [a.id for a in accts] or [-1]
    owner_id = owner()
    return {
        "transactions": db.scalar(select(func.count(Transaction.id)).where(Transaction.account_id.in_(ids),
                                                                            Transaction.moved_to.is_(None))) or 0,
        "values": db.scalar(select(func.count(BalanceSnapshot.id)).where(BalanceSnapshot.account_id.in_(ids))) or 0,
        "contributions": db.scalar(select(func.count(InvestmentFlow.id)).where(InvestmentFlow.account_id.in_(ids))) or 0,
        "receipts": (db.scalar(select(func.count(Receipt.id)).where(Receipt.owner_id == owner_id)) or 0) if owner_id else 0,
        "accounts": len(accts),
        "unconnected_accounts": sum(1 for a in accts if a.is_manual and not a.simplefin_id),
        "connected_accounts": sum(1 for a in accts if a.simplefin_id),
    }


def erase_personal(db: Session, user_id: int, remove_accounts: bool = False, receipts: bool = False,
                   redownload: bool = True) -> dict:
    """Erase everything on your Personal side that is history: every transaction (bank, CSV, typed) except ones moved
    to House (kept hidden so they can't come back and count twice), balance and
    investment history, and (if asked) receipts and the accounts that aren't connected to a bank. Kept: your login,
    settings, categories, rules, budgets, goals, bank connections and the shared House side.
    With `redownload`, the next bank sync fetches recent history again from the start."""
    from . import settings_store
    from .models import PlaidItem

    before = personal_summary(db)
    accts = _my_accounts(db)
    ids = [a.id for a in accts]
    if ids:
        kept = Transaction.moved_to.is_(None)  # moved charges stay hidden, so a re-sync matches them (see _csv_query)
        tx_ids = list(db.scalars(select(Transaction.id).where(Transaction.account_id.in_(ids), kept)))
        for chunk in (tx_ids[i:i + 500] for i in range(0, len(tx_ids), 500)):
            db.execute(update(Receipt).where(Receipt.transaction_id.in_(chunk)).values(transaction_id=None))
            db.execute(update(LoanPayment).where(LoanPayment.transaction_id.in_(chunk)).values(transaction_id=None))
            db.execute(update(Asset).where(Asset.transaction_id.in_(chunk)).values(transaction_id=None))
            db.execute(update(Transaction).where(Transaction.duplicate_of.in_(chunk)).values(duplicate_of=None))
            db.execute(update(Transaction).where(Transaction.moved_to.in_(chunk)).values(moved_to=None))
            db.execute(delete(DuplicateDecision).where(or_(DuplicateDecision.tx_a.in_(chunk),
                                                           DuplicateDecision.tx_b.in_(chunk))))
        db.execute(delete(Transaction).where(Transaction.account_id.in_(ids), kept))
        db.execute(delete(BalanceSnapshot).where(BalanceSnapshot.account_id.in_(ids)))
        db.execute(delete(InvestmentFlow).where(InvestmentFlow.account_id.in_(ids)))
        db.execute(delete(Holding).where(Holding.account_id.in_(ids)))
    if receipts:
        db.execute(delete(Receipt).where(Receipt.owner_id == user_id))
    removed = 0
    if remove_accounts:
        for a in accts:
            if a.is_manual and not a.simplefin_id:
                try:
                    with db.begin_nested():
                        db.delete(a)
                        db.flush()
                    removed += 1
                except IntegrityError:
                    pass
    if redownload:
        for item in db.scalars(select(PlaidItem).where(PlaidItem.owner_id == user_id)):
            item.cursor = None            # Plaid sends its history again on the next sync
        settings_store.put(db, "last_sync_at", None)  # SimpleFIN looks back its full first-sync window again
    db.commit()
    return {**before, "accounts_removed": removed, "receipts_removed": before["receipts"] if receipts else 0}
