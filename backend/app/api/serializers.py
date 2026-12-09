from decimal import Decimal

from sqlalchemy.orm import Session

from ..models import Account, Category, Rule, Transaction, User


def user_json(u: User) -> dict:
    return {"id": u.id, "username": u.username, "display_name": u.name, "is_admin": bool(u.is_admin),
            "house_access": bool(u.house_access), "house_slot": u.house_slot, "active": u.active is not False,
            "two_step": bool(u.totp_secret)}


def money(x) -> float | None:
    return None if x is None else float(round(Decimal(x), 2))


def account_json(a: Account) -> dict:
    return {"id": a.id, "name": a.name, "display_name": a.display_name, "label": a.label, "institution": a.institution,
            "book": a.book, "type": a.type, "currency": a.currency, "balance": money(a.balance),
            "available_balance": money(a.available_balance),
            "balance_date": a.balance_date.isoformat() if a.balance_date else None, "is_manual": a.is_manual,
            "hidden": a.hidden, "simplefin": bool(a.simplefin_id) and not (a.simplefin_id or "").startswith("plaid:"), "plaid": (a.simplefin_id or "").startswith("plaid:"), "loans_tracked": a.payment_match is not None,
            "interest_rate": float(a.interest_rate) if a.interest_rate is not None else None,
            "original_principal": money(a.original_principal), "monthly_payment": money(a.monthly_payment),
            "tax_type": a.tax_type}


def category_json(c: Category) -> dict:
    return {"id": c.id, "book": c.book, "name": c.name, "kind": c.kind, "color": c.color, "group": c.group_name or None}


def tx_json(t: Transaction) -> dict:
    return {"id": t.id, "account_id": t.account_id, "account": t.account.label if t.account else None,
            "book": t.account.book if t.account else None, "posted": t.posted.isoformat(), "amount": money(t.amount),
            "description": t.description, "payee": t.payee or t.description, "category_id": t.category_id,
            "category": t.category.name if t.category else None,
            "category_color": t.category.color if t.category else None,
            "category_kind": t.category.kind if t.category else None,
            "category_manual": t.category_manual, "pending": t.pending, "notes": t.notes, "split": t.split,
            "split_a_pct": float(t.split_a_pct) if t.split_a_pct is not None else None,
            "contributor": t.contributor, "source": t.source, "receipt_wanted": bool(t.receipt_wanted),
            "moved": t.source == "moved", "moved_from_house": t.source == "moved_house", "has_parts": bool(t.has_parts), "parent_id": t.parent_id, "asset_id": t.asset_id}


def rule_json(r: Rule, db: Session) -> dict:
    cat = db.get(Category, r.category_id) if r.category_id else None
    return {"id": r.id, "book": r.book, "match": r.match, "pattern": r.pattern, "account_id": r.account_id,
            "min_amount": money(r.min_amount), "max_amount": money(r.max_amount), "category_id": r.category_id,
            "category": cat.name if cat else None, "split": r.split, "contributor": r.contributor,
            "priority": r.priority, "move_house": bool(r.move_house),
            "house_category": _cat_name(db, r.house_category_id)}


def _cat_name(db: Session, cid: int | None) -> str | None:
    c = db.get(Category, cid) if cid else None
    return c.name if c else None


# ---------- request bodies ----------
