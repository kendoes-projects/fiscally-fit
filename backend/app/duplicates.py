"""Find transactions that are probably the same money counted twice.

Common causes in this app:
- a month typed into the spreadsheet / imported from the old sheet, and the same bill arriving from the bank;
- a transaction added by hand that later also syncs from SimpleFIN;
- the same account coming in from two bank feeds (SimpleFIN and Plaid);
- the bank re-issuing a charge with a new id.
Pending charges that later post are already swapped for the posted version when the bank syncs, so two *posted*
charges that each carry their own bank id are treated as two real purchases unless they're word-for-word the same
on the same day. Nothing is deleted: a confirmed duplicate gets `duplicate_of` set and is left out of every total.
"""
from collections import defaultdict
from decimal import Decimal
from difflib import SequenceMatcher

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .access import account_clause
from .grid import LEDGER_SOURCES, ledger_account
from .models import BANK_SOURCES, Account, DuplicateDecision, Transaction

SOURCE_LABEL = {"ledger": "Spreadsheet / import", "manual": "Added by hand", "bank": "From the bank"}


def _source(t: Transaction, ledger_id: int) -> str:
    if t.account_id == ledger_id and t.source in LEDGER_SOURCES:
        return "ledger"
    return "manual" if t.source == "manual" else "bank"


def _sim(a: Transaction, b: Transaction) -> float:
    x = (a.payee or a.description or "").lower()
    y = (b.payee or b.description or "").lower()
    if not x or not y:
        return 0.0
    return SequenceMatcher(None, x, y).ratio()


def _text(t: Transaction) -> str:
    return " ".join((t.description or t.payee or "").lower().split())


def _feed(t: Transaction) -> str:
    return {"plaid": "Plaid", "simplefin": "SimpleFIN"}.get(t.source, t.source)


def _different_people(a: Transaction, b: Transaction) -> bool:
    if {a.split, b.split} == {"a", "b"}:
        return True
    return bool(a.contributor and b.contributor and a.contributor != b.contributor)


def _same_month(a: Transaction, b: Transaction) -> bool:
    return (a.posted.year, a.posted.month) == (b.posted.year, b.posted.month)


def _cats_compatible(a: Transaction, b: Transaction) -> bool:
    return a.category_id is None or b.category_id is None or a.category_id == b.category_id


def _judge(a: Transaction, b: Transaction, sa: str, sb: str, exact: bool) -> tuple[str, str] | None:
    """Returns (confidence, reason) or None when the pair isn't a plausible duplicate."""
    if sa == sb == "ledger" or _different_people(a, b):
        return None
    days = abs((a.posted - b.posted).days)
    month = a.posted.strftime("%b %Y")
    if "ledger" in (sa, sb):
        if not (_same_month(a, b) or days <= 10) or not _cats_compatible(a, b):
            return None
        if a.category_id is None or b.category_id is None:
            return "possible", f"Same amount as a {month} spreadsheet entry; the bank charge has no category yet"
        if exact:
            return "likely", f"{month} is in the spreadsheet and the same bill also came from the bank"
        return "possible", f"{month} is in the spreadsheet with a slightly different amount than the bank charge"
    if days > 3:
        return None
    sim = _sim(a, b)
    if "manual" in (sa, sb):
        if sim >= 0.5 or (a.category_id and a.category_id == b.category_id):
            return "likely", "Added by hand and also came from the bank"
        return "possible", "Added by hand; a bank charge with the same amount is a few days away"
    # bank vs bank
    if a.source != b.source and a.source in BANK_SOURCES and b.source in BANK_SOURCES:
        # SimpleFIN and Plaid both bringing in the same charge
        if sim >= 0.5 or days <= 1:
            return "likely", f"The same charge came in from both {_feed(a)} and {_feed(b)}"
        return None
    if a.account_id != b.account_id:
        if sim < 0.85 or days > 1:
            return None
        return "possible", "The same charge appears on two accounts on the same day"
    # Same account, same feed. The bank gave each its own id, and pending charges were already swapped for their
    # posted versions at sync, so these are normally two real purchases (two coffees, auto-invest buys of different
    # funds). Only a word-for-word repeat on the same day looks like the bank sending one charge twice.
    if a.simplefin_id and b.simplefin_id and a.simplefin_id != b.simplefin_id:
        if days > 0 or _text(a) != _text(b) or (a.account and a.account.type == "investment"):
            return None
        return "possible", "The bank sent the exact same charge twice on the same day (it can also be two real purchases)"
    if sim < 0.8:
        return None
    return "possible", "Same amount and merchant within a few days (could be two real purchases)"


def find_duplicates(db: Session, book: str) -> list[dict]:
    ledger = ledger_account(db)
    txs = list(db.scalars(select(Transaction).join(Account).where(
        account_clause(Account, book), Account.hidden.is_(False), Transaction.pending.is_(False),
        Transaction.duplicate_of.is_(None))))
    if book == "house":  # in a cell set to "use my own amount" the bank's charge isn't counted, so nothing is doubled
        from .billing_month import locked_out
        out_ids = locked_out(db, txs)
        txs = [t for t in txs if t.id not in out_ids]
    decided = {(min(d.tx_a, d.tx_b), max(d.tx_a, d.tx_b)) for d in db.scalars(select(DuplicateDecision))}
    src = {t.id: _source(t, ledger.id) for t in txs}
    found: dict[tuple[int, int], dict] = {}

    def consider(a: Transaction, b: Transaction, exact: bool):
        key = (min(a.id, b.id), max(a.id, b.id))
        if key in decided or key in found:
            return
        verdict = _judge(a, b, src[a.id], src[b.id], exact)
        if not verdict:
            return
        conf, reason = verdict
        # Suggest hiding the hand-entered copy and keeping the bank's; between two bank rows, the newer one.
        rank = {"ledger": 0, "manual": 1, "bank": 2}
        hide, keep = (a, b) if (rank[src[a.id]], -a.id) < (rank[src[b.id]], -b.id) else (b, a)
        found[key] = {"confidence": conf, "reason": reason, "suggest_hide": hide.id, "a": keep, "b": hide}

    by_amount: dict[Decimal, list[Transaction]] = defaultdict(list)
    for t in txs:
        by_amount[t.amount].append(t)
    for group in by_amount.values():
        for i in range(len(group)):
            for j in range(i + 1, len(group)):
                consider(group[i], group[j], exact=True)

    # Spreadsheet months vs bank charges of the same bill whose amount differs a little (e.g. $2,622.00 vs $2,621.81).
    bank_by_cat_month: dict[tuple, list[Transaction]] = defaultdict(list)
    for t in txs:
        if src[t.id] == "bank" and t.category_id:
            bank_by_cat_month[(t.category_id, t.posted.year, t.posted.month)].append(t)
    for t in txs:
        if src[t.id] != "ledger" or not t.category_id:
            continue
        for b in bank_by_cat_month.get((t.category_id, t.posted.year, t.posted.month), []):
            if b.amount == t.amount or (b.amount < 0) != (t.amount < 0):
                continue
            tol = max(Decimal("1"), abs(t.amount) * Decimal("0.02"))
            if abs(b.amount - t.amount) <= tol:
                consider(t, b, exact=False)

    out = sorted(found.values(), key=lambda d: (d["confidence"] != "likely", -d["a"].posted.toordinal()))
    for d in out:
        for side in ("a", "b"):
            t = d[side]
            d[side] = {"id": t.id, "posted": t.posted.isoformat(), "amount": float(t.amount),
                       "payee": t.payee or t.description, "description": t.description,
                       "account": t.account.label if t.account else None,
                       "category": t.category.name if t.category else None,
                       "source": SOURCE_LABEL[src[t.id]]}
    return out[:300]


def mark_duplicate(db: Session, hide_id: int, keep_id: int) -> None:
    hide, keep = db.get(Transaction, hide_id), db.get(Transaction, keep_id)
    if not hide or not keep or hide.id == keep.id:
        raise ValueError("Pick two different transactions")
    hide.duplicate_of = keep.id
    db.commit()


def keep_both(db: Session, a: int, b: int) -> None:
    lo, hi = min(a, b), max(a, b)
    exists = db.scalar(select(DuplicateDecision).where(DuplicateDecision.tx_a == lo, DuplicateDecision.tx_b == hi))
    if not exists:
        db.add(DuplicateDecision(tx_a=lo, tx_b=hi))
        db.commit()


def hidden(db: Session, book: str) -> list[Transaction]:
    return list(db.scalars(select(Transaction).join(Account).where(
        account_clause(Account, book), Transaction.duplicate_of.is_not(None), Transaction.moved_to.is_(None)).order_by(Transaction.posted.desc())))


def restore(db: Session, tx_id: int) -> None:
    t = db.get(Transaction, tx_id)
    if not t:
        raise ValueError("Not found")
    if t.duplicate_of and t.source == "csv":  # remember it, so the bank-vs-CSV check doesn't hide it again
        keep_both(db, t.id, t.duplicate_of)
    t.duplicate_of = None
    db.commit()


# ---------- the bank (SimpleFIN) wins over a CSV import ----------
# Same account, same amount, within 3 days = the same charge, even when the wording differs
# ("Shop Distribution Los Angeles Ca" in a budgeting-app export vs "SHOP.COM" from the bank).
# Only ever pairs a CSV row with a bank row. Two bank rows are never merged: those are separate charges.
CSV_DAYS = 3


def _decided(db: Session, a: int, b: int) -> bool:
    lo, hi = min(a, b), max(a, b)
    return db.scalar(select(DuplicateDecision.id).where(DuplicateDecision.tx_a == lo, DuplicateDecision.tx_b == hi)) is not None


def csv_twin(db: Session, bank: Transaction, taken: set[int] | None = None) -> Transaction | None:
    """The CSV-imported copy of this bank transaction, if there is one."""
    from datetime import timedelta
    cands = db.scalars(select(Transaction).where(
        Transaction.account_id == bank.account_id, Transaction.source == "csv", Transaction.amount == bank.amount,
        Transaction.posted >= bank.posted - timedelta(days=CSV_DAYS), Transaction.posted <= bank.posted + timedelta(days=CSV_DAYS),
        or_(Transaction.duplicate_of.is_(None), Transaction.moved_to.is_not(None))))  # a moved copy still counts
    best = None
    for c in cands:
        if (taken and c.id in taken) or _decided(db, c.id, bank.id):
            continue
        if best is None or abs((c.posted - bank.posted).days) < abs((best.posted - bank.posted).days):
            best = c
    return best


def absorb(db: Session, bank: Transaction, copy: Transaction, overwrite: bool = True) -> None:
    """Keep the bank row; bring over what you'd set on the CSV copy; hide the copy (it can be restored)."""
    from .models import LoanPayment, Receipt
    keep_mine = not overwrite and (bank.category_manual or bank.reviewed)
    if copy.category_id and not keep_mine:
        bank.category_id, bank.category_manual = copy.category_id, copy.category_manual
        bank.cat_source, bank.cat_confidence = copy.cat_source or "import", copy.cat_confidence
    if copy.notes and not bank.notes:
        bank.notes = copy.notes
    if not keep_mine:
        bank.split, bank.split_a_pct, bank.contributor = copy.split, copy.split_a_pct, copy.contributor
        if copy.reviewed is not None:
            bank.reviewed = copy.reviewed
    for r in db.scalars(select(Receipt).where(Receipt.transaction_id == copy.id)):
        r.transaction_id = bank.id
    if not db.scalar(select(LoanPayment.id).where(LoanPayment.transaction_id == bank.id)):
        for lp in db.scalars(select(LoanPayment).where(LoanPayment.transaction_id == copy.id)):
            lp.transaction_id = bank.id
    if copy.moved_to:  # the copy was moved to the other side: the kept row takes its place, so it stays hidden too
        bank.moved_to, bank.duplicate_of, copy.moved_to = copy.moved_to, copy.moved_to, None
    copy.duplicate_of = bank.id


def csv_cleanup(db: Session, book: str, apply: bool = False) -> dict:
    """Existing data: hide every CSV row that the bank also has. With apply=False, just count."""
    taken: set[int] = set()
    pairs = []
    banks = db.scalars(select(Transaction).join(Account).where(
        account_clause(Account, book), Transaction.source.in_(BANK_SOURCES), Transaction.duplicate_of.is_(None),
        Transaction.moved_to.is_(None)).order_by(Transaction.posted))
    for b in banks:
        c = csv_twin(db, b, taken)
        if c is None:
            continue
        taken.add(c.id)
        pairs.append((b, c))
        if apply:
            absorb(db, b, c, overwrite=False)
    if apply:
        db.commit()
    return {"count": len(pairs), "hidden_ids": [c.id for _, c in pairs],
            "examples": [{"date": c.posted.isoformat(), "amount": float(c.amount), "csv": c.description, "bank": b.description,
                          "account": b.account.label} for b, c in pairs[:8]]}


def undo_cleanup(db: Session, ids: list[int]) -> int:
    n = 0
    for i in ids:
        t = db.get(Transaction, i)
        if t is not None and t.duplicate_of and t.source == "csv" and access_ok(t):
            keep_both(db, t.id, t.duplicate_of)
            t.duplicate_of = None
            n += 1
    db.commit()
    return n


def access_ok(t: Transaction) -> bool:
    from .access import can_see_account
    return can_see_account(t.account)
