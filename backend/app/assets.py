"""Assets: what you paid, what it costs to keep, what it's worth now, and the cost per month of owning it.

Value now = your own estimate if you gave one, else straight-line: price falls evenly to resale % over its life.
Costs = charges you linked to it (repairs, parts, accessories, insurance riders)."""
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from .access import owner
from .models import Asset, Transaction

KINDS = ("Vehicle", "Electronics", "Appliance", "Furniture", "Tools", "Instrument", "Jewelry", "Other")
LIFE = {"Vehicle": 12, "Electronics": 4, "Appliance": 12, "Furniture": 10, "Tools": 10, "Instrument": 20, "Jewelry": 30, "Other": 7}
RESALE = {"Vehicle": 20, "Electronics": 5, "Appliance": 0, "Furniture": 5, "Tools": 10, "Instrument": 50, "Jewelry": 60, "Other": 0}


def mine(db: Session) -> list[Asset]:
    return list(db.scalars(select(Asset).where(Asset.owner_id == owner()).order_by(Asset.purchased_on.desc().nullslast(), Asset.id)))


def get(db: Session, aid: int) -> Asset | None:
    a = db.get(Asset, aid)
    return a if a is not None and a.owner_id == owner() else None


def to_json(db: Session, a: Asset, today: date | None = None) -> dict:
    today = today or date.today()
    price = float(a.price or 0)
    life = float(a.life_years or LIFE.get(a.kind, 7))
    resale = float(a.resale_pct if a.resale_pct is not None else RESALE.get(a.kind, 0))
    end = a.sold_on or today
    years = max(0.0, (end - a.purchased_on).days / 365.25) if a.purchased_on else 0.0
    straight = price - (price - price * resale / 100) * min(1.0, years / life) if life else price
    value = float(a.value_now) if a.value_now is not None and not a.sold_on else (float(a.sold_for or 0) if a.sold_on else straight)
    costs = list(db.scalars(select(Transaction).where(Transaction.asset_id == a.id).order_by(Transaction.posted.desc())))
    upkeep = sum(float(-t.amount) for t in costs)
    owned_months = max(1.0, years * 12)
    total_cost = price + upkeep - value  # what owning it has really cost so far (what you'd get back counts)
    w_days = (a.warranty_until - today).days if a.warranty_until else None
    return {"id": a.id, "name": a.name, "kind": a.kind, "purchased_on": a.purchased_on.isoformat() if a.purchased_on else None,
            "price": price, "transaction_id": a.transaction_id, "life_years": life, "resale_pct": resale,
            "value_now": round(value, 2), "value_typed": a.value_now is not None, "straight_line": round(straight, 2),
            "upkeep": round(upkeep, 2), "cost_so_far": round(total_cost, 2), "per_month": round(total_cost / owned_months, 2),
            "years_owned": round(years, 1), "life_left": round(max(0.0, life - years), 1),
            "warranty_until": a.warranty_until.isoformat() if a.warranty_until else None, "warranty_days": w_days,
            "sold_on": a.sold_on.isoformat() if a.sold_on else None, "sold_for": float(a.sold_for) if a.sold_for is not None else None,
            "vault_id": a.vault_id, "notes": a.notes,
            "costs": [{"id": t.id, "posted": t.posted.isoformat(), "payee": t.payee or t.description, "amount": float(-t.amount)}
                      for t in costs[:30]]}


def save(db: Session, a: Asset | None, body: dict) -> Asset:
    if a is None:
        a = Asset(owner_id=owner(), name="New asset")
        db.add(a)
    for k in ("name", "kind", "notes"):
        if k in body and body[k] is not None:
            setattr(a, k, str(body[k])[:120 if k == "name" else 2000] if k != "kind" else (body[k] if body[k] in KINDS else "Other"))
    for k in ("purchased_on", "warranty_until", "sold_on"):
        if k in body:
            setattr(a, k, date.fromisoformat(body[k]) if body[k] else None)
    for k in ("price", "value_now", "sold_for"):
        if k in body:
            setattr(a, k, Decimal(str(body[k])) if body[k] not in (None, "") else None)
    for k in ("life_years", "resale_pct"):
        if k in body:
            setattr(a, k, Decimal(str(body[k])) if body[k] not in (None, "") else None)
    for k in ("transaction_id", "vault_id"):
        if k in body:
            setattr(a, k, int(body[k]) if body[k] else None)
    if a.transaction_id and not a.price:
        t = db.get(Transaction, a.transaction_id)
        if t is not None:
            a.price = abs(Decimal(t.amount))
            a.purchased_on = a.purchased_on or t.posted
    db.commit()
    return a


def link(db: Session, a: Asset, tx_ids: list[int], on: bool = True) -> None:
    from .access import account_clause
    from .models import Account
    for tid in tx_ids:
        t = db.scalar(select(Transaction).join(Account).where(Transaction.id == int(tid), account_clause(Account, "personal")))
        if t is not None:
            t.asset_id = a.id if on else None
    db.commit()


def suggestions(db: Session, today: date | None = None) -> list[dict]:
    """Big one-off purchases in the last two years that could be assets (not already tracked)."""
    from datetime import timedelta

    from .stats import book_transactions, classify
    today = today or date.today()
    have = {a.transaction_id for a in mine(db) if a.transaction_id}
    out = []
    for t in book_transactions(db, "personal", today - timedelta(days=730), today + timedelta(days=1)):
        if t.amount <= -300 and t.id not in have and classify(t, "personal") == "expense" \
                and (t.category is None or t.category.name.lower() not in ("rent", "housing", "housing (to house)", "insurance", "taxes", "loan payments", "car payment")):
            out.append({"id": t.id, "posted": t.posted.isoformat(), "payee": t.payee or t.description, "amount": float(-t.amount),
                        "category": t.category.name if t.category else None})
    return sorted(out, key=lambda x: -x["amount"])[:15]
