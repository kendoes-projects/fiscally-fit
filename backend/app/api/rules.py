import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import access
from ..access import account_clause, personal_clause
from ..db import get_db
from ..models import Account, Category, Rule, Transaction
from ..rules import apply_rules
from .deps import _404, check_book, current_user
from .schemas import RuleBody
from .serializers import rule_json

log = logging.getLogger("finance")
router = APIRouter()

@router.post("/api/rules/quick")
def quick_rule(body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    """'Always do this for this payee': a rule from a fix you just made."""
    from .. import quick_rules
    try:
        return quick_rules.make(db, body)
    except ValueError as e:
        raise HTTPException(400, str(e))

@router.get("/api/rules")
def list_rules(book: str, db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(book)
    return [rule_json(r, db) for r in db.scalars(select(Rule).where(Rule.book == book, personal_clause(Rule.owner_id) if book == "personal" else Rule.book == "house").order_by(Rule.priority.desc(), Rule.id.desc()))]

@router.post("/api/rules")
def create_rule(body: RuleBody, db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(body.book)
    if body.match not in ("contains", "starts", "regex") or not body.pattern.strip():
        raise HTTPException(400, "Give the rule some text to match")
    r = Rule(book=body.book, match=body.match, pattern=body.pattern.strip(), account_id=body.account_id,
             min_amount=body.min_amount, max_amount=body.max_amount, category_id=body.category_id,
             split=body.split, contributor=body.contributor, priority=body.priority,
             owner_id=access.owner() if body.book == "personal" else None)
    if body.category_id is not None and not access.can_see_category(db.get(Category, body.category_id)):
        raise HTTPException(400, "Unknown category")
    db.add(r)
    db.flush()
    applied = 0
    if body.apply_existing:
        txs = list(db.scalars(select(Transaction).join(Account).where(account_clause(Account, body.book),
                                                                      Transaction.category_manual.is_(False))))
        applied = apply_rules(db, txs)
    db.commit()
    return {**rule_json(r, db), "applied": applied}

@router.delete("/api/rules/{rid}")
def delete_rule(rid: int, db: Session = Depends(get_db), _=Depends(current_user)):
    r = db.get(Rule, rid) or _404()
    if (r.book == "house" and not access.has_house()) or (r.book == "personal" and r.owner_id != access.owner()):
        _404()
    db.delete(r)
    db.commit()
    return {"ok": True}

# stats
