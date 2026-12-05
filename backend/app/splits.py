"""Split one charge into parts with their own categories (a Target run that's groceries + household + a gift).

The original stays as it came from the bank, marked has_parts, and stops counting; the parts (same account, date
and payee, source "split", parent_id = the original) count instead. Parts always add up to the original.
Receipt line items can fill the parts in."""
import json
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Category, Receipt, Transaction


def parts(db: Session, t: Transaction) -> list[Transaction]:
    return list(db.scalars(select(Transaction).where(Transaction.parent_id == t.id).order_by(Transaction.id)))


def split(db: Session, t: Transaction, lines: list[dict]) -> list[Transaction]:
    if t.parent_id:
        raise ValueError("That's already a part of a split charge")
    if t.pending:
        raise ValueError("Wait until this charge posts (it's still pending), then split it")
    if t.duplicate_of or t.moved_to:
        raise ValueError("This charge doesn't count (duplicate or moved), so it can't be split")
    total = Decimal(t.amount)
    sign = Decimal(-1) if total < 0 else Decimal(1)
    clean = []
    for ln in lines:
        amt = Decimal(str(ln.get("amount") or 0)).quantize(Decimal("0.01"))
        if amt <= 0:
            continue
        cid = ln.get("category_id")
        cat = db.get(Category, int(cid)) if cid else None
        if cid and (cat is None or cat.book != t.account.book):
            raise ValueError("Pick categories from this side (Personal or House)")
        clean.append((amt, cat, str(ln.get("note") or "")[:120]))
    if len(clean) < 2:
        raise ValueError("A split needs at least two parts")
    got = sum(a for a, _, _ in clean)
    if got != abs(total):
        raise ValueError(f"The parts add up to ${got:,.2f} but the charge is ${abs(total):,.2f}")
    for p in parts(db, t):
        db.delete(p)
    db.flush()
    out = []
    for amt, cat, note in clean:
        p = Transaction(account_id=t.account_id, posted=t.posted, amount=amt * sign, description=t.description,
                        payee=t.payee, category_id=cat.id if cat else None, category_manual=bool(cat), cat_source="manual" if cat else None,
                        source="split", parent_id=t.id, notes=note or None, reviewed=True, split=t.split,
                        split_a_pct=t.split_a_pct, contributor=t.contributor, for_month=t.for_month)
        db.add(p)
        out.append(p)
    t.has_parts = True
    t.reviewed = True
    db.commit()
    return out


def unsplit(db: Session, t: Transaction) -> None:
    for p in parts(db, t):
        db.delete(p)
    t.has_parts = False
    db.commit()


def from_receipt(db: Session, t: Transaction) -> list[dict]:
    """Suggested parts from the receipt matched to this charge: one line per item, tax spread across them."""
    r = db.scalar(select(Receipt).where(Receipt.transaction_id == t.id))
    if r is None or not r.items_json:
        return []
    items = [i for i in json.loads(r.items_json) if i.get("price")]
    if not items:
        return []
    total = abs(Decimal(t.amount))
    sub = sum(Decimal(str(i["price"])) for i in items)
    if sub <= 0:
        return []
    scale = total / sub
    lines, used = [], Decimal(0)
    for k, i in enumerate(items):
        amt = (Decimal(str(i["price"])) * scale).quantize(Decimal("0.01")) if k < len(items) - 1 else total - used
        used += amt
        lines.append({"amount": float(amt), "note": i.get("name", "")[:120], "category_id": t.category_id})
    return lines
