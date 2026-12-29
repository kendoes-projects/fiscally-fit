"""Move Personal transactions to the House side (for stretches when house costs went through a personal account), and back.

The House copy is a normal House transaction. The Personal original is kept but hidden (`duplicate_of` + `moved_to`),
so SimpleFIN still matches it on the next sync instead of bringing the charge back into Personal."""
import json
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import access
from .access import account_clause, category_clause
from .models import SPLITS, Account, Category, Transaction

MOVED_ACCOUNT = "Paid from personal accounts"
# Personal category -> House category, when the names differ
SAME = {"groceries": "food", "dining": "food", "housing (to house)": "rent", "phone": "phone", "insurance": "renter's insurance"}


def options(db: Session) -> dict:
    access.require_house()
    accts = list(db.scalars(select(Account).where(account_clause(Account, "house"), Account.hidden.is_not(True)).order_by(Account.name)))
    cats = list(db.scalars(select(Category).where(category_clause(Category, "house")).order_by(Category.name)))
    return {"accounts": [{"id": a.id, "name": a.label} for a in accts], "default_account": MOVED_ACCOUNT,
            "categories": [{"id": c.id, "name": c.name, "kind": c.kind} for c in cats]}


def _house_account(db: Session, ref: str) -> Account:
    if ref.startswith("acct:"):
        a = db.get(Account, int(ref[5:]))
        if a is None or a.book != "house" or not access.can_see_account(a):
            raise HTTPException(400, "Pick a House account")
        return a
    name = (ref[4:] if ref.startswith("new:") else ref).strip()[:120] or MOVED_ACCOUNT
    for a in db.scalars(select(Account).where(account_clause(Account, "house"))):
        if a.name.lower() == name.lower():
            return a
    a = Account(name=name, book="house", owner_id=access.owner(), type="other", is_manual=True, balance=Decimal("0"),
                institution="Moved from Personal")
    db.add(a)
    db.flush()
    return a


def move(db: Session, ids: list[int], account: str, split: str = "shared", category_id: int | None = None,
         per_row: dict[int, dict] | None = None) -> dict:
    from .autocat import auto_categorize

    access.require_house()
    if split not in SPLITS:
        split = "shared"
    dest = _house_account(db, account or f"new:{MOVED_ACCOUNT}")
    house_cats = {c.id: c for c in db.scalars(select(Category).where(category_clause(Category, "house")))}
    by_name = {c.name.lower(): c for c in house_cats.values()}
    if category_id is not None and category_id not in house_cats:
        raise HTTPException(400, "Pick a House category")
    moved, skipped, copies = 0, 0, []
    for tid in ids[:5000]:
        t = db.get(Transaction, tid)
        if t is None or not access.can_see_account(t.account) or t.account.book != "personal" or t.duplicate_of or t.moved_to:
            skipped += 1
            continue
        row = (per_row or {}).get(tid, {})
        row_cat = row.get("category_id")
        row_split = row.get("split") if row.get("split") in SPLITS else split
        cat = house_cats.get(int(row_cat)) if row_cat else house_cats.get(category_id) if category_id else (by_name.get(t.category.name.lower()) or by_name.get(SAME.get(t.category.name.lower(), "")) if t.category else None)
        c = Transaction(account_id=dest.id, posted=t.posted, amount=t.amount, description=t.description, payee=t.payee,
                        notes=t.notes, pending=t.pending, source="moved", split=row_split if t.amount < 0 else "shared",
                        category_id=cat.id if cat else None, category_manual=bool(cat), cat_source="manual" if cat else None,
                        reviewed=True)
        c.account = dest
        db.add(c)
        db.flush()
        t.moved_to = c.id
        t.duplicate_of = c.id  # leaves the original out of every Personal total and list
        copies.append(c)
        moved += 1
    todo = [c for c in copies if c.category_id is None]
    sorted_ = auto_categorize(db, todo, use_ai=False) if todo else {}
    db.commit()
    from collections import Counter

    from .rules import clean_payee
    places = Counter((db.get(Transaction, c.id).payee or clean_payee(c.description or "")) for c in copies)
    return {"moved": moved, "skipped": skipped, "account": dest.label, "account_ref": f"acct:{dest.id}",
            "moved_ids": [t for t in ids[:5000] if (db.get(Transaction, t) or Transaction()).moved_to],
            "places": [{"name": n, "count": k} for n, k in places.most_common(6) if n],
            "sorted": sum(sorted_.values()) if sorted_ else 0,
            "uncategorized": sum(1 for c in copies if c.category_id is None)}


def settle_moved(db: Session) -> None:
    """After a bank sync: a charge moved while it was pending follows its original (posted, final amount and date),
    and goes away if the bank dropped it."""
    for c in db.scalars(select(Transaction).where(Transaction.pending.is_(True), Transaction.source.in_(("moved", FROM_HOUSE)))):
        orig = db.scalar(select(Transaction).where(Transaction.moved_to == c.id))
        if orig is None:
            db.delete(c)
        else:
            c.pending, c.amount, c.posted = orig.pending, orig.amount, orig.posted
    db.commit()


def move_back(db: Session, ids: list[int]) -> dict:
    """Undo: delete the House copies and show the Personal originals again."""
    access.require_house()
    back = 0
    for tid in ids[:5000]:
        c = db.get(Transaction, tid)
        if c is None or not access.can_see_account(c.account) or c.source != "moved":
            continue
        orig = db.scalar(select(Transaction).where(Transaction.moved_to == c.id))
        if orig is not None and access.can_see_account(orig.account):
            orig.moved_to, orig.duplicate_of = None, None
        elif orig is not None:
            continue  # someone else's personal transaction: only they can move it back
        db.delete(c)
        back += 1
    db.commit()
    return {"moved_back": back}


# ---------- finding House costs that went through Personal accounts ----------
HOUSE_WORDS = {
    "utility": ["eversource", "national grid", "nstar", "water", "sewer", "town of", "city of", "electric", "gas co", "propane"],
    "internet": ["comcast", "xfinity", "verizon fios", "fios", "spectrum", "starlink", "rcn", "astound"],
    "rent": ["rent", "apartment", "apts", "property mgmt", "property management", "realty", "landlord", "leasing", "zillow rent"],
    "insurance": ["lemonade", "renters", "assurant"],
    "cat": ["chewy", "petco", "petsmart", "cat food", "pet food", "kitty", "litter", "vet"],
    "supplies": ["home depot", "lowe", "bed bath", "ikea", "wayfair"],
}
MAX_FIND = 300


def _norm(t) -> str:
    from .ai import _norm_payee
    return _norm_payee(t)


def find(db: Session, start=None, end=None, use_ai: bool = True) -> dict:
    """Personal transactions that look like House costs. Pure pattern matching first (free); then, if a bigger model
    is set up and use_ai, it double-checks the list and recommends a House category and split for each."""
    import re
    import statistics
    from collections import Counter, defaultdict

    from . import ai

    access.require_house()
    house_tx = list(db.scalars(select(Transaction).join(Account).where(
        account_clause(Account, "house"), Transaction.duplicate_of.is_(None)).order_by(Transaction.posted.desc()).limit(6000)))
    q = select(Transaction).join(Account).where(account_clause(Account, "personal"), Transaction.duplicate_of.is_(None),
                                                 Transaction.moved_to.is_(None), Transaction.amount < 0)
    if start:
        q = q.where(Transaction.posted >= start)
    if end:
        q = q.where(Transaction.posted <= end)
    personal = list(db.scalars(q.order_by(Transaction.posted.desc()).limit(20000)))
    house_cats = {c.id: c for c in db.scalars(select(Category).where(category_clause(Category, "house")))}
    by_name = {c.name.lower(): c for c in house_cats.values()}

    in_house: dict[str, list] = defaultdict(list)
    for t in house_tx:
        if t.amount < 0:
            in_house[_norm(t)].append(t)
    in_personal = Counter(_norm(t) for t in personal)
    house_months = {(t.posted.year, t.posted.month) for t in house_tx if t.amount < 0 and t.source != "moved"}
    first_house = min((t.posted for t in house_tx if t.source != "moved"), default=None)

    def guess_cat(t, hist):
        if hist:
            top = Counter(h.category_id for h in hist if h.category_id).most_common(1)
            if top:
                return house_cats.get(top[0][0])
        name = (t.category.name.lower() if t.category else "")
        return by_name.get(name) or by_name.get(SAME.get(name, ""))

    cands = []
    for t in personal:
        key, text = _norm(t), f"{t.payee} {t.description}".lower()
        if t.category and (t.category.kind in ("transfer", "income", "contribution") or "to house" in t.category.name.lower()):
            continue  # money you sent to House is already a contribution there
        hist = in_house.get(key, [])
        score, why = 0.0, []
        if hist:
            share = len(hist) / (len(hist) + in_personal[key])
            typical = statistics.median(float(h.amount) for h in hist)
            close = abs(float(t.amount) - typical) <= max(5.0, abs(typical) * 0.35)
            score = 0.45 + 0.4 * share + (0.1 if close else 0)
            why.append(f"paid from House {len(hist)}x" + (f" (usually {money_s(typical)})" if close else ""))
        word_cat = None
        for group, words in HOUSE_WORDS.items():
            hit = next((w for w in words if re.search(r"\b" + re.escape(w), text)), None)
            if hit:
                score = max(score, 0.55 if group in ("supplies", "cat") else 0.7)
                why.append(f"looks like {group}")
                opts = {"utility": ["water"] if hit in ("water", "sewer") else ["gas (utility)"] if hit in ("gas co", "propane") else ["electric"],
                        "internet": ["internet"], "rent": ["rent"], "insurance": ["renter's insurance", "renters insurance"],
                        "cat": ["cat supplies", "pet supplies"] if hit == "litter" else ["cat food", "pet food", "cat supplies", "pet supplies"],
                        "supplies": ["house supplies"]}[group]
                word_cat = next((by_name[o] for o in opts if o in by_name), None)
                break
        hc = guess_cat(t, hist) or word_cat
        if hc and t.category and hc.name.lower() == t.category.name.lower():
            score += 0.1
            why.append(f"same category as House ({hc.name})")
        if score <= 0:
            continue
        if (t.posted.year, t.posted.month) not in house_months and (first_house is None or t.posted >= first_house):
            score += 0.1
            why.append("House had no spending that month")
        cands.append({"t": t, "score": min(score, 0.97), "why": why, "cat": hc})
    cands.sort(key=lambda c: -c["score"])
    cands = cands[:MAX_FIND]

    model, used_ai = None, False
    cloud = ai.cloud_settings(db)
    if use_ai and cands and cloud["ready"]:
        model, used_ai = cloud["model"], True
        payee_lines = []
        for key, hs in sorted(in_house.items(), key=lambda kv: -len(kv[1]))[:120]:
            cats = Counter(h.category.name for h in hs if h.category)
            payee_lines.append(f"- {key} | {len(hs)}x | {', '.join(n for n, _ in cats.most_common(2)) or '?'} | typical {money_s(statistics.median(float(h.amount) for h in hs))}")
        names = sorted(c.name for c in house_cats.values() if c.kind == "expense")
        schema = {"type": "object", "properties": {"items": {"type": "array", "items": {"type": "object", "properties": {
            "id": {"type": "integer"}, "move": {"type": "boolean"}, "confidence": {"type": "number"},
            "category": {"type": "string", "enum": names + ["Unsure"]}, "split": {"type": "string", "enum": ["shared", "a", "b"]},
            "reason": {"type": "string"}}, "required": ["id", "move", "confidence", "category", "split", "reason"]}}}, "required": ["items"]}
        from .house import people
        ppl = people()
        system = ("Two housemates share household costs on a 'House' ledger. For a while some house costs were paid from one "
                  f"person's personal accounts by mistake. Decide for each personal transaction whether it was really a shared "
                  f"house cost that should move to the House ledger. Learn from what the House ledger normally pays for. Ordinary "
                  "personal spending (eating out alone, personal shopping, gas for their own car, subscriptions) stays personal. "
                  f"split: 'shared' = 50/50, 'a' = only {ppl['a']}, 'b' = only {ppl['b']}. Confidence 0-1. Reason: a few words.")
        context = (f"HOUSE CATEGORIES: {', '.join(names)}\n\nWHAT THE HOUSE LEDGER PAYS FOR (place | times | category | typical):\n"
                   + ("\n".join(payee_lines) or "(nothing yet)")
                   + f"\n\nMonths with House spending: {', '.join(f'{y}-{m:02d}' for y, m in sorted(house_months)[-36:]) or 'none'}")
        verdict = {}
        for i in range(0, len(cands), 50):
            batch = cands[i:i + 50]
            lines = [f"[{c['t'].id}] {c['t'].payee or ''} | raw: \"{c['t'].description}\" | {money_s(float(c['t'].amount))} | "
                     f"{c['t'].posted:%b %d %Y} | {c['t'].account.label} | personal category: "
                     f"{c['t'].category.name if c['t'].category else 'none'} | hints: {'; '.join(c['why'])}" for c in batch]
            raw = ai.cloud_chat(db, system, context + "\n\nDECIDE THESE:\n" + "\n".join(lines), schema, timeout=240)
            try:
                for it in json.loads(raw).get("items", []):
                    verdict[int(it.get("id"))] = it
            except (ValueError, AttributeError, TypeError) as exc:
                raise ai.AIError("The model's answer couldn't be read. Try again.") from exc
        kept = []
        for c in cands:
            v = verdict.get(c["t"].id)
            if not v:
                continue
            try:
                conf = max(0.0, min(1.0, float(v.get("confidence", 0.5))))
            except (TypeError, ValueError):
                conf = 0.5
            if not v.get("move") or conf < 0.4:
                continue
            c["score"], c["ai_reason"] = conf, str(v.get("reason") or "")[:140]
            c["cat"] = by_name.get(str(v.get("category") or "").lower()) or c["cat"]
            c["split"] = v.get("split") if v.get("split") in ("shared", "a", "b") else "shared"
            kept.append(c)
        cands = sorted(kept, key=lambda c: -c["score"])

    return {"model": model, "used_ai": used_ai, "looked_at": len(personal),
            "suggestions": [{"id": c["t"].id, "payee": c["t"].payee or c["t"].description, "description": c["t"].description,
                             "amount": float(c["t"].amount), "posted": c["t"].posted.isoformat(), "account": c["t"].account.label,
                             "category": c["t"].category.name if c["t"].category else None,
                             "house_category_id": c["cat"].id if c.get("cat") else None,
                             "house_category": c["cat"].name if c.get("cat") else None,
                             "split": c.get("split", "shared"), "confidence": round(c["score"], 2),
                             "reason": c.get("ai_reason") or "; ".join(c["why"])} for c in cands]}


def money_s(x: float) -> str:
    return f"{'+' if x > 0 else '-'}${abs(x):,.2f}"


# ---------- the other way: House transactions that were really one person's own ----------
PERSONAL_MOVED_ACCOUNT = "Paid from House accounts"
FROM_HOUSE = "moved_house"  # source of a Personal copy made from a House transaction
BACK = {v: k for k, v in SAME.items()}  # House category name -> Personal one, when the names differ


def personal_options(db: Session) -> dict:
    access.require_house()
    accts = list(db.scalars(select(Account).where(account_clause(Account, "personal"), Account.hidden.is_not(True)).order_by(Account.name)))
    cats = list(db.scalars(select(Category).where(category_clause(Category, "personal")).order_by(Category.name)))
    return {"accounts": [{"id": a.id, "name": a.label} for a in accts], "default_account": PERSONAL_MOVED_ACCOUNT,
            "categories": [{"id": c.id, "name": c.name, "kind": c.kind} for c in cats]}


def _personal_account(db: Session, ref: str) -> Account:
    if ref.startswith("acct:"):
        a = db.get(Account, int(ref[5:]))
        if a is None or a.book != "personal" or not access.can_see_account(a):
            raise HTTPException(400, "Pick one of your Personal accounts")
        return a
    name = (ref[4:] if ref.startswith("new:") else ref).strip()[:120] or PERSONAL_MOVED_ACCOUNT
    for a in db.scalars(select(Account).where(account_clause(Account, "personal"))):
        if a.name.lower() == name.lower():
            return a
    a = Account(name=name, book="personal", owner_id=access.owner(), type="other", is_manual=True, balance=Decimal("0"),
                institution="Moved from House")
    db.add(a)
    db.flush()
    return a


def move_to_personal(db: Session, ids: list[int], account: str, category_id: int | None = None) -> dict:
    """Move House transactions to your Personal side. A House copy that came from Personal goes back to the
    original; anything else gets a Personal copy, and the House original is hidden (kept, so a sync matches it)."""
    from .autocat import auto_categorize

    access.require_house()
    dest = _personal_account(db, account or f"new:{PERSONAL_MOVED_ACCOUNT}")
    my_cats = {c.id: c for c in db.scalars(select(Category).where(category_clause(Category, "personal")))}
    by_name = {c.name.lower(): c for c in my_cats.values()}
    if category_id is not None and category_id not in my_cats:
        raise HTTPException(400, "Pick a Personal category")
    moved, restored, skipped, copies, back = 0, 0, 0, [], []
    for tid in ids[:5000]:
        t = db.get(Transaction, tid)
        if t is None or not access.can_see_account(t.account) or t.account.book != "house" or t.duplicate_of or t.moved_to:
            skipped += 1
            continue
        if t.source == "moved":  # it came from someone's Personal side: put the original back instead of copying
            back.append(tid)
            continue
        cat = my_cats.get(category_id) if category_id else (
            by_name.get(t.category.name.lower()) or by_name.get(BACK.get(t.category.name.lower(), "")) if t.category else None)
        c = Transaction(account_id=dest.id, posted=t.posted, amount=t.amount, description=t.description, payee=t.payee,
                        notes=t.notes, pending=t.pending, source=FROM_HOUSE, split="shared",
                        category_id=cat.id if cat else None, category_manual=bool(cat), cat_source="manual" if cat else None,
                        reviewed=True)
        c.account = dest
        db.add(c)
        db.flush()
        t.moved_to = c.id
        t.duplicate_of = c.id  # leaves the House original out of every House total, split and settle-up
        copies.append(c)
        moved += 1
    if back:
        restored = move_back(db, back)["moved_back"]
        skipped += len(back) - restored
    todo = [c for c in copies if c.category_id is None]
    if todo:
        auto_categorize(db, todo, use_ai=False)
    db.commit()
    return {"moved": moved + restored, "restored": restored, "skipped": skipped, "account": dest.label,
            "uncategorized": sum(1 for c in copies if db.get(Transaction, c.id).category_id is None)}


def move_back_to_house(db: Session, ids: list[int]) -> dict:
    """Undo: delete the Personal copies and show the House originals again."""
    access.require_house()
    back = 0
    for tid in ids[:5000]:
        c = db.get(Transaction, tid)
        if c is None or not access.can_see_account(c.account) or c.source != FROM_HOUSE:
            continue
        orig = db.scalar(select(Transaction).where(Transaction.moved_to == c.id))
        if orig is not None:
            orig.moved_to, orig.duplicate_of = None, None
        db.delete(c)
        back += 1
    db.commit()
    return {"moved_back": back}
