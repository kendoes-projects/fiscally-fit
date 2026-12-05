"""Card payments and transfers between your own accounts are not spending.

A $100 card purchase and the $100 payment to the card would otherwise count as $200 of spending. This files both
sides of a transfer under the "Transfers" category (kind = transfer), so only the purchase counts.

Two ways to spot one:
  1. a pair: money out of one of your accounts and the same amount into another of yours within 4 days
  2. wording: a card payment from checking ("CHASE CREDIT CRD EPAY", "AMEX EPAYMENT") when the card isn't connected,
     or the card's own "PAYMENT THANK YOU" line

Only uncategorized rows, or rows the app guessed (AI / payee history), are changed - never anything you set yourself
or a rule set. Transfers to the joint House account keep their "Housing (to House)" category."""
import logging
import re
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Account, Category, Transaction

log = logging.getLogger(__name__)

OUT_WORDS = re.compile(
    r"(credit ?cr?d|crd ?(epay|pmt|autopay)|card ?(payment|pmt)|cc ?(payment|pmt)|epayment|e-payment|"
    r"amex|american express|discover|capital one.*(pmt|payment|online)|citi.*(card|autopay|payment)|"
    r"chase.*(card|epay|autopay)|applecard|apple card|gs bank|synchrony|barclay|wells fargo card|bilt|"
    r"autopay|payment to .*card|bank of america.*(card|crd))", re.I)
IN_WORDS = re.compile(r"(payment.{0,6}thank|thank you.{0,4}payment|autopay payment|online payment|mobile payment|"
                      r"payment received|ach payment|electronic payment|internet payment|payment - thank)", re.I)
XFER_WORDS = re.compile(r"(transfer (to|from)|online transfer|mobile transfer|internal transfer|"
                        r"to (savings|checking)|from (savings|checking))", re.I)
# money that leaves your accounts for good, even when an amount happens to match a deposit somewhere
NOT_XFER = re.compile(r"(atm|w/d|withdrawal at|debit purchase|purchase|pos |zelle|venmo|cash app|paypal|apple cash|"
                      r"square cash|western union|check #|fee)", re.I)
GUESSED = (None, "ai", "history", "transfer")


def _changeable(t: Transaction) -> bool:
    if t.category_manual or t.pending or t.duplicate_of or t.moved_to:
        return False
    if t.category is not None:
        name = (t.category.name or "").lower()
        if "to house" in name or t.category.kind in ("transfer", "contribution"):
            return False
        if t.cat_source not in GUESSED:
            return False
    return True


_cat_cache: dict[tuple, int | None] = {}


def _transfer_category(db: Session, owner_id: int | None) -> Category | None:
    q = select(Category).where(Category.book == "personal", Category.kind == "transfer")
    q = q.where(Category.owner_id == owner_id) if owner_id is not None else q
    cats = list(db.scalars(q))
    return next((c for c in cats if c.name.lower() == "transfers"), cats[0] if cats else None)


def _file(db: Session, t: Transaction, why: str) -> bool:
    cat = _transfer_category(db, t.account.owner_id)
    if cat is None:
        return False
    t.category_id = cat.id
    t.category = cat
    t.cat_source = "transfer"
    t.notes = t.notes if t.notes else None
    if t.reviewed is False:
        t.reviewed = True
    return True


BRANDS = {"amex": ("amex", "american express"), "american express": ("amex", "american express"),
          "discover": ("discover",), "chase": ("chase",), "citi": ("citi",), "capital one": ("capital one",),
          "apple": ("apple",), "applecard": ("apple",), "gs bank": ("apple", "goldman"), "synchrony": ("synchrony",),
          "barclay": ("barclay",), "wells fargo": ("wells",), "bilt": ("bilt",), "bank of america": ("bank of america", "boa")}


def _card_in_ledger(db: Session, t: Transaction, text: str) -> bool:
    """Is the card this payment goes to one of this person's card accounts in Fiscally Fit?"""
    low = text.lower()
    wanted = {n for k, names in BRANDS.items() if k in low for n in names}
    if not wanted:
        return False
    cards = db.scalars(select(Account).where(Account.type == "credit", Account.owner_id == t.account.owner_id,
                                             Account.hidden.is_(False)))
    return any(any(w in f"{c.institution or ''} {c.name} {c.display_name or ''}".lower() for w in wanted) for c in cards)


def detect(db: Session, since: date | None = None, ids: list[int] | None = None, owner_id: int | None = None) -> dict:
    """File card payments and transfers between your own Personal accounts as Transfers.
    ids: only look at these new transactions (their partners can be older). Returns counts and what changed."""
    since = since or (date.today() - timedelta(days=800))
    base = (select(Transaction).join(Account).where(Account.book == "personal", Account.hidden.is_(False),
                                                    Transaction.pending.is_(False), Transaction.duplicate_of.is_(None), Transaction.has_parts.isnot(True),
                                                    Transaction.moved_to.is_(None), Transaction.posted >= since - timedelta(days=5)))
    if owner_id is not None:
        base = base.where(Account.owner_id == owner_id)
    rows = list(db.scalars(base))
    focus = set(ids) if ids is not None else None
    changed: list[dict] = []
    paired: set[int] = set()

    # 1. pairs between two of the same person's accounts
    ins: dict[tuple, list[Transaction]] = defaultdict(list)
    for t in rows:
        if t.amount > 0:
            ins[(t.account.owner_id, t.amount)].append(t)
    for out in sorted((t for t in rows if t.amount < 0), key=lambda t: t.posted):
        if out.id in paired:
            continue
        cands = [i for i in ins.get((out.account.owner_id, -out.amount), [])
                 if i.id not in paired and i.account_id != out.account_id and abs((i.posted - out.posted).days) <= 4]
        if focus is not None and out.id not in focus and not any(c.id in focus for c in cands):
            continue
        if len(cands) != 1:
            # several same-amount deposits: only trust it when exactly one is on a card / savings account
            cands = [c for c in cands if c.account.type in ("credit", "savings", "loan", "investment")]
            if len(cands) != 1:
                continue
        inn = cands[0]
        # a paycheck or a refund isn't a transfer: one side has to be a card/savings/loan, or the words have to say so
        kinds = {out.account.type, inn.account.type}
        otext, itext = f"{out.payee} {out.description}", f"{inn.payee} {inn.description}"
        worded = OUT_WORDS.search(otext) or XFER_WORDS.search(otext) or IN_WORDS.search(itext) or XFER_WORDS.search(itext) \
            or (inn.account.type in ("credit", "loan") and re.search(r"payment|pymt|pmt", itext, re.I))
        if not worded or NOT_XFER.search(out.payee or out.description or "") or not kinds & {"credit", "savings", "loan", "investment", "checking"}:
            continue
        if not (_changeable(out) or _changeable(inn)):
            paired |= {out.id, inn.id}
            continue
        paired |= {out.id, inn.id}
        for t in (out, inn):
            if _changeable(t) and _file(db, t, "pair"):
                changed.append({"id": t.id, "posted": t.posted.isoformat(), "amount": float(t.amount), "payee": t.payee,
                                "account": t.account.label, "why": "pair"})

    # 2. wording alone (the other side isn't in Fiscally Fit)
    for t in rows:
        if t.id in paired or (focus is not None and t.id not in focus) or not _changeable(t):
            continue
        text = f"{t.payee} {t.description}"
        hit = None
        if NOT_XFER.search(t.payee or t.description or "") and not (t.amount > 0 and t.account.type == "credit"):
            continue
        if t.amount < 0 and t.account.type in ("checking", "savings") and OUT_WORDS.search(text) \
                and not re.search(r"(annual fee|interest charge|late fee|purchase)", text, re.I):
            # only when that card is in Fiscally Fit: its purchases are already counted there. A payment to a card
            # Fiscally Fit can't see stays as spending, or that money would vanish from your totals.
            if _card_in_ledger(db, t, text):
                hit = "card payment"
        elif t.amount > 0 and t.account.type == "credit" and IN_WORDS.search(text):
            hit = "card payment received"
        elif XFER_WORDS.search(text) and t.account.type in ("checking", "savings"):
            hit = "transfer"
        if hit and _file(db, t, hit):
            changed.append({"id": t.id, "posted": t.posted.isoformat(), "amount": float(t.amount), "payee": t.payee,
                            "account": t.account.label, "why": hit})
    db.commit()
    return {"filed": len(changed), "items": changed[:200]}
