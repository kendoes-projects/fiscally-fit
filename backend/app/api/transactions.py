import logging
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from .. import access, duplicates, fieldcrypt, move_house
from ..access import account_clause, category_clause, ensure_account, ensure_tx
from ..db import get_db
from ..models import BANK_SOURCES, SPLITS, Account, Category, Transaction
from ..rules import clean_payee
from .deps import _404, ai_call, check_book, current_user, parse_day
from .schemas import ManualTx, TxPatch
from .serializers import tx_json

log = logging.getLogger("finance")
router = APIRouter()

@router.get("/api/transactions")
def list_transactions(book: str, start: str | None = None, end: str | None = None, account_id: int | None = None,
                      category_id: int | None = None, uncategorized: bool = False, q: str | None = None,
                      limit: int = 200, offset: int = 0, db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(book)
    query = select(Transaction).join(Account).where(account_clause(Account, book), Transaction.duplicate_of.is_(None))
    if start:
        query = query.where(Transaction.posted >= parse_day(start))
    if end:
        query = query.where(Transaction.posted <= parse_day(end))
    if account_id:
        query = query.where(Transaction.account_id == account_id)
    if category_id:
        query = query.where(Transaction.category_id == category_id)
    if uncategorized:
        query = query.where(Transaction.category_id.is_(None))
    if q:
        like = f"%{q}%"
        query = query.where(or_(Transaction.description.ilike(like), Transaction.payee.ilike(like),
                                Transaction.id.in_(fieldcrypt.search_notes(db, q))))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(query.order_by(Transaction.posted.desc(), Transaction.id.desc()).limit(min(limit, 1000)).offset(offset))
    uncats = db.scalar(select(func.count(Transaction.id)).join(Account).where(
        account_clause(Account, book), Transaction.category_id.is_(None), Transaction.duplicate_of.is_(None)))
    return {"total": total, "uncategorized": uncats, "items": [tx_json(t) for t in rows]}

@router.get("/api/move-to-house")
def move_house_options(db: Session = Depends(get_db), _=Depends(current_user)):
    return move_house.options(db)

@router.post("/api/move-to-house")
def move_house_run(body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    ids = [int(i) for i in body.get("ids") or []]
    if not ids:
        raise HTTPException(400, "Pick some transactions")
    cid = body.get("category_id")
    per_row = {int(r["id"]): r for r in body.get("rows") or [] if isinstance(r, dict) and r.get("id")}
    return move_house.move(db, ids, str(body.get("account") or ""), str(body.get("split") or "shared"),
                           int(cid) if cid not in (None, "") else None, per_row)

@router.post("/api/move-to-house/find")
def move_house_find(body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    s_, e_ = body.get("start"), body.get("end")
    return ai_call(lambda: move_house.find(db, parse_day(s_) if s_ else None, parse_day(e_) if e_ else None,
                                           body.get("use_ai", True) is not False))

@router.post("/api/move-to-house/undo")
def move_house_undo(body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    return move_house.move_back(db, [int(i) for i in body.get("ids") or []])

@router.get("/api/move-to-personal")
def move_personal_options(db: Session = Depends(get_db), _=Depends(current_user)):
    return move_house.personal_options(db)

@router.post("/api/move-to-personal")
def move_personal_run(body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    ids = [int(i) for i in body.get("ids") or []]
    if not ids:
        raise HTTPException(400, "Pick some transactions")
    cid = body.get("category_id")
    return move_house.move_to_personal(db, ids, str(body.get("account") or ""), int(cid) if cid not in (None, "") else None)

@router.post("/api/move-to-personal/undo")
def move_personal_undo(body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    return move_house.move_back_to_house(db, [int(i) for i in body.get("ids") or []])

@router.get("/api/transactions/by-category")
def transactions_by_category(book: str, start: str | None = None, end: str | None = None, q: str | None = None,
                             db: Session = Depends(get_db), _=Depends(current_user)):
    """Every category with its count and money in/out for the range (plus Uncategorized)."""
    check_book(book)
    query = select(Transaction.category_id, func.count(Transaction.id),
                   func.sum(func.coalesce(Transaction.amount, 0)),
                   func.sum(case((Transaction.amount < 0, Transaction.amount), else_=0)),
                   func.max(Transaction.posted)) \
        .join(Account).where(account_clause(Account, book), Transaction.duplicate_of.is_(None))
    if start:
        query = query.where(Transaction.posted >= parse_day(start))
    if end:
        query = query.where(Transaction.posted <= parse_day(end))
    if q:
        like = f"%{q}%"
        query = query.where(or_(Transaction.description.ilike(like), Transaction.payee.ilike(like),
                                Transaction.id.in_(fieldcrypt.search_notes(db, q))))
    cats = {c.id: c for c in db.scalars(select(Category).where(category_clause(Category, book)))}
    groups = []
    for cid, n, net, out, last in db.execute(query.group_by(Transaction.category_id)):
        c = cats.get(cid) if cid else None
        groups.append({"category_id": cid, "name": c.name if c else "Uncategorized", "color": c.color if c else None,
                       "kind": c.kind if c else None, "group": (c.group_name or None) if c else None, "count": n,
                       "net": float(net or 0), "money_out": float(-(out or 0)), "money_in": float((net or 0) - (out or 0)),
                       "last": last.isoformat() if last else None})
    groups.sort(key=lambda g: (g["category_id"] is not None, -abs(float(g["net"] or 0))))
    return {"groups": groups}

@router.patch("/api/transactions/{tid}")
def patch_transaction(tid: int, body: TxPatch, db: Session = Depends(get_db), _=Depends(current_user)):
    t = ensure_tx(db.get(Transaction, tid))
    if body.category_id is not None and not access.can_see_category(db.get(Category, body.category_id)):
        raise HTTPException(400, "Unknown category")
    if body.clear_category:
        t.category_id, t.category_manual, t.cat_source, t.cat_confidence = None, False, None, None
    if body.category_id is not None:
        t.category_id, t.category_manual, t.cat_source, t.cat_confidence = body.category_id, True, "manual", None
        if t.reviewed is False:
            t.reviewed = True
    if body.notes is not None:
        t.notes = body.notes
    if body.split is not None:
        if body.split not in SPLITS:
            raise HTTPException(400, "Unknown split")
        t.split = body.split
        t.split_a_pct = body.split_a_pct if body.split == "custom" else None
    if body.clear_contributor:
        t.contributor = None
    if body.contributor is not None:
        t.contributor = body.contributor if body.contributor in ("a", "b") else None
    if body.for_month is not None:
        if body.for_month == "":
            t.for_month = None
        else:
            try:
                y, m = map(int, body.for_month.split("-")[:2])
                t.for_month = date(y, m, 1)
            except ValueError:
                raise HTTPException(400, "Month should look like 2026-07")
            if t.for_month == t.posted.replace(day=1) and not (t.category and t.category.early_days and t.posted.day <= t.category.early_days):
                t.for_month = None
    db.commit()
    db.refresh(t)
    out = tx_json(t)
    if body.category_id is not None:
        from ..review import same_payee
        out["same_payee"] = len(same_payee(db, t))
    return out

@router.post("/api/transactions")
def create_transaction(body: ManualTx, db: Session = Depends(get_db), _=Depends(current_user)):
    a = ensure_account(db.get(Account, body.account_id))
    if body.category_id is not None and not access.can_see_category(db.get(Category, body.category_id)):
        raise HTTPException(400, "Unknown category")
    t = Transaction(account_id=a.id, posted=parse_day(body.posted), amount=body.amount, description=body.description,
                    payee=clean_payee(body.description), category_id=body.category_id,
                    category_manual=body.category_id is not None, split=body.split, contributor=body.contributor,
                    source="manual")
    db.add(t)
    db.commit()
    db.refresh(t)
    return tx_json(t)

@router.delete("/api/transactions/{tid}")
def delete_transaction(tid: int, db: Session = Depends(get_db), _=Depends(current_user)):
    t = ensure_tx(db.get(Transaction, tid))
    if t.source in BANK_SOURCES:
        raise HTTPException(400, "Bank transactions can't be deleted; they would come back on the next sync.")
    db.delete(t)
    db.commit()
    return {"ok": True}

# duplicates
@router.post("/api/transactions/{tid}/restore")
def restore_tx(tid: int, db: Session = Depends(get_db), _=Depends(current_user)):
    ensure_tx(db.get(Transaction, tid))
    try:
        duplicates.restore(db, tid)
    except ValueError:
        _404()
    return {"ok": True}

# local AI (Ollama)

# full review of all sorted history by the bigger model (only when asked)
