import re
from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Rule, Transaction

_NOISE = [
    r"\bPOS (PURCHASE|DEBIT|WITHDRAWAL)\b", r"\bDEBIT CARD PURCHASE\b", r"\bPURCHASE AUTHORIZED ON \d\d/\d\d\b",
    r"\bRECURRING PAYMENT\b", r"\bCHECKCARD \d{4}\b", r"\bACH (DEBIT|CREDIT)\b", r"\bCARD \d{4}\b",
    r"\b\d{2}/\d{2}(/\d{2,4})?\b", r"#\s?\d+", r"\*+\s?\d+", r"\bX{2,}\d+\b", r"\b\d{5,}\b",
    r"\b\d{3}-\d{3}-\d{4}\b",
]


def clean_payee(description: str) -> str:
    text = (description or "").upper()
    ach = re.match(r"ORIG CO NAME:\s*(.+?)\s+CO ENTRY DESCR", text)  # Chase's bank-transfer lines: keep just the company
    text = ach.group(1) if ach else text.removeprefix("ORIG CO NAME:")
    for pat in _NOISE:
        text = re.sub(pat, " ", text)
    text = re.sub(r"[^A-Z0-9&'.\- ]", " ", text)
    words = [w for w in text.split() if w not in {"-", "."}]
    cleaned = " ".join(words[:5]).strip()
    if not cleaned:
        return (description or "").strip()[:80]
    return cleaned.title()[:80]


def rule_matches(rule: Rule, tx: Transaction) -> bool:
    if rule.account_id and rule.account_id != tx.account_id:
        return False
    amt = abs(tx.amount)
    if rule.min_amount is not None and amt < rule.min_amount:
        return False
    if rule.max_amount is not None and amt > rule.max_amount:
        return False
    text = tx.description or ""
    pat = rule.pattern or ""
    if rule.match == "regex":
        try:
            return re.search(pat, text, re.IGNORECASE) is not None
        except re.error:
            return False
    if rule.match == "starts":
        return text.lower().startswith(pat.lower()) or (tx.payee or "").lower().startswith(pat.lower())
    return pat.lower() in text.lower() or pat.lower() in (tx.payee or "").lower()


def apply_rules(db: Session, txs: Iterable[Transaction], overwrite: bool = False) -> int:
    rules = list(db.scalars(select(Rule).order_by(Rule.priority.desc(), Rule.id.desc())))
    by_book: dict[str, list[Rule]] = {}
    for r in rules:
        by_book.setdefault(r.book, []).append(r)
    # personal rules only apply to their owner's own accounts
    changed = 0
    for tx in txs:
        book = tx.account.book if tx.account else None
        if not book or (tx.category_manual and not overwrite):
            continue
        for rule in by_book.get(book, []):
            if book == "personal" and rule.owner_id != tx.account.owner_id:
                continue
            if rule_matches(rule, tx):
                if rule.category_id:
                    tx.category_id = rule.category_id
                if rule.split:
                    tx.split = rule.split
                if rule.contributor:
                    tx.contributor = rule.contributor
                changed += 1
                break
    return changed
