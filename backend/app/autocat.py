"""Automatic categorization for new transactions: your rules, then your past choices, then the local AI."""
import logging
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import ai
from .access import acting_as
from .models import Account, Transaction, User
from .rules import apply_rules

log = logging.getLogger(__name__)
LOW_CONFIDENCE = 0.6
AI_BATCH = 40     # rows per prompt, so the category list never falls out of the model's context
AI_MAX = 120      # per sync; a first sync of 90 days leaves the rest for Review
AI_TIMEOUT = 45   # seconds per batch


def _payee_key(t: Transaction) -> str:
    return (t.payee or t.description or "").strip().lower()


def payee_history(db: Session, account: Account, exclude: set[int]) -> dict[str, int]:
    """payee -> category from the most recent transaction you sorted yourself (or that you reviewed)."""
    q = (select(Transaction).join(Account).where(Transaction.category_id.is_not(None), Account.book == account.book,
                                                 Account.hidden.is_(False), Transaction.duplicate_of.is_(None),
                                                 Transaction.moved_to.is_(None))
         .order_by(Transaction.posted.desc(), Transaction.id.desc()).limit(3000))
    if account.book == "personal":
        q = q.where(Account.owner_id == account.owner_id)
    out: dict[str, int] = {}
    for t in db.scalars(q):
        if t.id in exclude:
            continue
        trusted = t.category_manual or t.cat_source in ("manual", "rule", "history", "import") or (t.cat_source == "ai" and t.reviewed)
        if trusted or t.cat_source is None:
            out.setdefault(_payee_key(t), t.category_id)
    return out


def auto_categorize(db: Session, txs: list[Transaction], client=None, use_ai: bool = True) -> dict[str, int]:
    counts = {"rule": 0, "history": 0, "ai": 0}
    # Accounts not yet assigned to Personal or House are left alone until they are.
    todo = [t for t in txs if not t.category_manual and t.category_id is None and t.account
            and t.account.book in ("personal", "house")]
    if not todo:
        return counts
    ids = {t.id for t in todo}
    for t in todo:  # 1. rules
        before = t.category_id
        apply_rules(db, [t])
        if t.category_id and t.category_id != before:
            t.cat_source = "rule"
            counts["rule"] += 1
    groups: dict[tuple, list[Transaction]] = defaultdict(list)
    for t in todo:
        if t.category_id is None:
            groups[(t.account.book, t.account.owner_id)].append(t)
    leftovers: dict[tuple, list[Transaction]] = defaultdict(list)
    for key, items in groups.items():  # 2. your past choices
        hist = payee_history(db, items[0].account, ids)
        for t in items:
            cid = hist.get(_payee_key(t))
            if cid:
                t.category_id, t.cat_source = cid, "history"
                counts["history"] += 1
            else:
                leftovers[key].append(t)
    db.commit()  # save rules/history results before the (slower) AI step, so nothing waits on it
    if use_ai and leftovers and ai.get_settings(db)["ready"]["categorize"]:  # 3. AI (local, or the bigger model if chosen)
        for (book, owner_id), items in leftovers.items():
            user = db.get(User, owner_id) if owner_id else None
            items = sorted(items, key=lambda t: t.posted, reverse=True)[:AI_MAX]  # newest first; older ones wait for Review
            for i in range(0, len(items), AI_BATCH):
                batch = items[i:i + AI_BATCH]
                try:
                    if book == "personal" and user:
                        with acting_as(user):
                            picks = ai.classify_transactions(db, book, batch, client, timeout=AI_TIMEOUT)
                    else:
                        picks = ai.classify_transactions(db, book, batch, client, timeout=AI_TIMEOUT)
                except Exception as exc:  # noqa: BLE001 — never let the AI break a sync
                    log.warning("AI categorizing skipped: %s", exc)
                    break
                by_id = {t.id: t for t in batch}
                for p in picks:
                    t = by_id.get(p["transaction_id"])
                    if t and t.category_id is None:
                        t.category_id, t.cat_source, t.cat_confidence = p["category_id"], "ai", p["confidence"]
                        counts["ai"] += 1
                db.commit()
    db.commit()
    return counts
