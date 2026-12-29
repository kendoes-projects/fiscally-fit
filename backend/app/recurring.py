"""Find recurring charges (bills and subscriptions) and work out when the next one is due."""
import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session

from .access import account_clause, has_house, owner
from .grid import LEDGER_SOURCES, ledger_account
from .house import people
from .models import Account, Bill, RecurringOverride, Transaction
from .stats import add_months

FREQS = [  # name, min gap, max gap, per year
    ("weekly", 6, 8, 52), ("monthly", 25, 36, 12), ("quarterly", 84, 98, 4), ("yearly", 350, 380, 1)]
SUB_CATEGORIES = {"Subscriptions", "Entertainment"}
# Everyday spending that can look regular but isn't a bill (a monthly grocery run).
VARIABLE = {"Groceries", "Dining", "Gas & auto", "Shopping", "Food", "House supplies", "Cat food", "Cat supplies", "Pet food", "Pet supplies",
            "Personal care", "Gifts", "Travel", "Health"}


def _norm(text: str) -> str:
    """The payee without punctuation, "&" vs "and", or company endings, so one biller is one group."""
    t = re.sub(r"[^a-z ]", " ", (text or "").lower().replace("&", " and ").removeprefix("orig co name"))
    t = re.sub(r"\b(inc|llc|ltd|corp|co)\b", " ", t)
    return " ".join(w for w in t.split() if len(w) > 1)[:60] or (text or "").lower()[:60]


def _norm_v1(text: str) -> str:
    """How _norm worked before spellings were merged: names and labels saved back then are stored under these keys."""
    t = re.sub(r"[^a-z ]", " ", (text or "").lower())
    return " ".join(w for w in t.split() if len(w) > 1)[:60] or (text or "").lower()[:60]


def _next_date(last: date, freq: str, gap: float) -> date:
    if freq == "monthly":
        return add_months(last, 1)
    if freq == "quarterly":
        return add_months(last, 3)
    if freq == "yearly":
        return add_months(last, 12)
    return last + timedelta(days=round(gap))


def _step(d: date, freq: str, n: int) -> date:
    if freq == "monthly":
        return add_months(d, n)
    if freq == "quarterly":
        return add_months(d, 3 * n)
    if freq == "yearly":
        return add_months(d, 12 * n)
    return d + timedelta(weeks=n)


def detect(db: Session, book: str | None = None, today: date | None = None) -> list[dict]:
    today = today or date.today()
    ledger = ledger_account(db)
    q = (select(Transaction).join(Account).where(
        Account.hidden.is_(False), Account.book.is_not(None), account_clause(Account, book), Transaction.pending.is_(False),
        Transaction.duplicate_of.is_(None), Transaction.amount < 0,
        Transaction.posted >= today - timedelta(days=420)))
    overrides = {o.key: o for o in db.scalars(select(RecurringOverride))}
    groups: dict[str, list[Transaction]] = defaultdict(list)
    part_cats: dict[int, set[int | None]] = defaultdict(set)
    for t in db.scalars(q):
        if t.parent_id:  # part of a split charge: the bank takes the whole charge once
            part_cats[t.parent_id].add(t.category_id)
            continue
        if t.account_id == ledger.id and t.source in LEDGER_SOURCES:
            if not t.category_id or t.amount == 0:
                continue
            key = f"{t.account.book}|sheet|{t.category_id}|{t.split}"
        elif t.account.book == "personal":
            key = f"personal:{t.account.owner_id}|{_norm(t.payee or t.description)}"
        else:
            key = f"house|{_norm(t.payee or t.description)}"
        groups[key].append(t)

    found = []
    bank_categories = set()
    for key, txs in groups.items():
        txs.sort(key=lambda t: t.posted)
        # one charge per month for spreadsheet rows; merge same-day splits
        dates = sorted({t.posted for t in txs})
        if len(dates) < 2:
            continue
        gaps = [(b - a).days for a, b in zip(dates, dates[1:])]
        g = median(gaps)
        freq = next((f for f in FREQS if f[1] <= g <= f[2]), None)
        if not freq:
            continue
        name_f, _, _, per_year = freq
        if name_f != "yearly" and len(dates) < 3:
            continue
        amounts = [-t.amount for t in txs]
        med = median(amounts)
        steady = sum(1 for a in amounts if abs(a - med) <= med * Decimal("0.25")) / len(amounts)
        if steady < 0.6:
            continue
        last = txs[-1]
        nxt = _next_date(last.posted, name_f, g)
        ended = (today - last.posted).days > g * 1.6
        recent = [-t.amount for t in txs[-3:]]
        expected = median(recent)
        prev_amt = -txs[-2].amount if len(txs) >= 2 else None
        cat = last.category.name if last.category else None
        ov = overrides.get(key)
        if "|sheet|" not in key:
            who = key.split("|", 1)[0]
            ov = ov or next((overrides[k] for k in (f"{who}|{_norm_v1(t.payee or t.description)}" for t in reversed(txs)) if k in overrides), None)
        if ov and ov.label == "ignore":
            continue
        if "|sheet|" not in key and last.category and last.category.name in VARIABLE and ov is None:
            continue
        constant = max(amounts) - min(amounts) <= med * Decimal("0.02")
        kind = ov.label if ov and ov.label in ("bill", "subscription") else (
            "subscription" if (cat in SUB_CATEGORIES or (constant and med < 100 and "|sheet|" not in key)) else "bill")
        source = "spreadsheet" if "|sheet|" in key else ("manual" if last.source == "manual" else "bank")
        if source == "bank":
            bank_categories |= {(last.account.book, c) for c in part_cats.get(last.id) or {last.category_id} if c}
        if ov and ov.name:
            name = ov.name
        elif source == "spreadsheet":
            name = (cat or "Bill") + (f" · {people()[last.split]}" if last.split in ("a", "b") else "")
        else:
            name = last.payee or last.description
        found.append({
            "key": key, "name": name, "book": last.account.book, "category": cat,
            "category_id": last.category_id, "amount": float(round(expected, 2)), "frequency": name_f,
            "next_due": nxt.isoformat(), "days_until": (nxt - today).days, "last_date": last.posted.isoformat(),
            "last_amount": float(-last.amount), "previous_amount": float(prev_amt) if prev_amt is not None else None,
            "increased": bool(prev_amt and -last.amount > prev_amt * Decimal("1.02") and (kind == "subscription" or steady >= 0.9)),
            "kind": kind, "source": source, "ended": ended, "occurrences": len(dates),
            "yearly_cost": float(round(expected * per_year, 2)), "split": last.split})
    # Once the bank shows a bill, drop the spreadsheet copy of it.
    found = [r for r in found if not (r["source"] == "spreadsheet" and (r["book"], r["category_id"]) in bank_categories)]
    for b in db.scalars(select(Bill)):
        if book and b.book != book:
            continue
        if (b.book == "house" and not has_house()) or (b.book == "personal" and b.owner_id != owner()):
            continue
        nxt = manual_next(b, today)
        found.append({"key": f"bill:{b.id}", "bill_id": b.id, "name": b.name, "book": b.book, "category": None,
                      "category_id": None, "amount": float(b.amount),
                      "frequency": "monthly" if b.every_months == 1 else ("quarterly" if b.every_months == 3 else
                                                                          "yearly" if b.every_months == 12 else f"every {b.every_months} months"),
                      "next_due": nxt.isoformat(), "days_until": (nxt - today).days, "last_date": None,
                      "last_amount": None, "previous_amount": None, "increased": False,
                      "kind": "subscription" if b.is_subscription else "bill", "source": "manual", "ended": False,
                      "occurrences": None, "yearly_cost": float(round(b.amount * Decimal(12) / max(1, b.every_months), 2)),
                      "split": "shared"})
    found.sort(key=lambda r: (r["ended"], r["next_due"]))
    return found


def manual_next(b: Bill, today: date) -> date:
    start = b.start_month or today.replace(day=1)
    d = start
    for _ in range(600):
        day = min(b.day_of_month, 28) if b.day_of_month > 28 else b.day_of_month
        cand = d.replace(day=day)
        if cand >= today:
            return cand
        d = add_months(d, max(1, b.every_months))
    return today


def calendar(db: Session, year: int, month: int, book: str | None = None, today: date | None = None) -> list[dict]:
    """Every expected charge falling in the given month, projected from each series' next due date."""
    today = today or date.today()
    first = date(year, month, 1)
    after = add_months(first, 1)
    out = []
    for r in detect(db, book, today):
        if r["ended"]:
            continue
        freq = r["frequency"] if r["frequency"] in ("weekly", "monthly", "quarterly", "yearly") else "monthly"
        nxt = date.fromisoformat(r["next_due"])
        for n in range(-60, 60):
            d = _step(nxt, freq, n)
            if d >= after:
                break
            if d >= first:
                out.append({"date": d.isoformat(), "name": r["name"], "amount": r["amount"], "kind": r["kind"],
                            "book": r["book"], "key": r["key"], "past": d < today})
    out.sort(key=lambda x: x["date"])
    return out
