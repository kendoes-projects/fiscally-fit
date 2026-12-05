"""One-click rules from fixes you just made: "Always put Walmart in Shopping", "Always move the electric company to House"."""
import re
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import access
from .models import Category, Rule, Transaction
from .rules import clean_payee


def pattern_for(txs: list[Transaction]) -> str:
    """The text that identifies this payee: the most common cleaned-up payee name."""
    names = Counter((t.payee or clean_payee(t.description or "")).strip() for t in txs if (t.payee or t.description))
    if not names:
        raise ValueError("No transactions to make a rule from")
    name = names.most_common(1)[0][0]
    # drop trailing store numbers / locations so "Walmart 1234 Springfield" also matches other Walmarts
    name = re.sub(r"\s+(#?\d+.*|[A-Z]{2})$", "", name).strip() or name
    return name[:120]


def make(db: Session, body: dict) -> dict:
    book = body.get("book", "personal")
    if book not in ("personal", "house") or (book == "house" and not access.has_house()):
        raise ValueError("Unknown book")
    ids = [int(i) for i in body.get("tx_ids") or []][:2000]
    txs = [t for t in (db.get(Transaction, i) for i in ids) if t is not None and access.can_see_account(t.account)]
    pattern = (body.get("pattern") or "").strip() or pattern_for(txs)
    cat_id = body.get("category_id")
    if cat_id is not None and not access.can_see_category(db.get(Category, int(cat_id))):
        raise ValueError("Unknown category")
    house = body.get("house") or None
    owner = access.owner() if book == "personal" else None
    r = db.scalar(select(Rule).where(Rule.book == book, Rule.owner_id.is_(owner) if owner is None else Rule.owner_id == owner,
                                     Rule.match == "contains", Rule.pattern == pattern))
    if r is None:
        r = Rule(book=book, owner_id=owner, match="contains", pattern=pattern, priority=5)
        db.add(r)
    if cat_id is not None:
        r.category_id = int(cat_id)
    if house:
        acct = str(house.get("account") or "")
        r.move_house = True
        r.house_account_id = int(acct[5:]) if acct.startswith("acct:") else None
        r.house_category_id = int(house["category_id"]) if house.get("category_id") else None
        r.split = house.get("split") if house.get("split") in ("shared", "a", "b") else "shared"
    db.commit()
    return {"id": r.id, "pattern": pattern, "category_id": r.category_id, "move_house": bool(r.move_house)}


def house_moves(db: Session, txs: list[Transaction]) -> int:
    """After a sync: move new personal transactions that match an 'always move to House' rule."""
    from .move_house import move
    from .rules import rule_matches
    rules = list(db.scalars(select(Rule).where(Rule.book == "personal", Rule.move_house.is_(True))))
    if not rules:
        return 0
    moved = 0
    for t in txs:
        if t.account is None or t.account.book != "personal" or t.duplicate_of or t.moved_to:
            continue
        r = next((r for r in rules if r.owner_id == t.account.owner_id and rule_matches(r, t)), None)
        if r is None:
            continue
        with access.acting_as_id(t.account.owner_id):
            res = move(db, [t.id], f"acct:{r.house_account_id}" if r.house_account_id else "", r.split or "shared",
                       r.house_category_id)
        moved += res["moved"]
    return moved
