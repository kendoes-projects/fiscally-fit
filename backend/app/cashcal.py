"""Bills & paydays: the next 60 days for a checking account, with its balance projected day by day.

What moves the balance:
- paychecks and other regular deposits into the account (found from its history)
- regular bills and transfers paid straight from it (rent, Roth IRA, car loan, subscriptions on the debit card)
- credit card payments: each card paid from this account is expected on its usual day, for about what you owe on it now
- everyday spending on the debit card, spread out at its usual daily pace
Bills typed in by hand on Bills & subscriptions count too.
"""
import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from statistics import median

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import settings_store
from .access import account_clause
from .datefmt import md, wmd
from .models import Account, Transaction
from .recurring import _norm, detect, manual_next
from .stats import add_months

DAYS = 60
CARD_WORDS = re.compile(r"\b(card|crd|cc|epay|autopay|credit|amex|american express|discover|chase|citi|capital one|apple card|"
                        r"barclay|synchrony)\b", re.I)
ALIASES = {"amex": "american express", "american express": "amex", "cap one": "capital one", "boa": "bank of america"}


def checking_accounts(db: Session, book: str) -> list[Account]:
    accts = list(db.scalars(select(Account).where(account_clause(Account, book), Account.hidden.is_(False),
                                                  Account.type.in_(("checking", "cash", "depository")))))
    counts = {a.id: 0 for a in accts}
    for t in db.scalars(select(Transaction).where(Transaction.account_id.in_(list(counts)),
                                                  Transaction.posted >= date.today() - timedelta(days=90))):
        counts[t.account_id] += 1
    return sorted(accts, key=lambda a: -counts[a.id])


def _series(dates: list[date]) -> tuple[str, float] | None:
    """weekly / biweekly / semimonthly / monthly, from the gaps between dates."""
    if len(dates) < 2:
        return None
    gaps = [(b - a).days for a, b in zip(dates, dates[1:])]
    g = median(gaps)
    if 6 <= g <= 8:
        return "weekly", 7
    if 12 <= g <= 17:
        days = {d.day for d in dates[-6:]}
        # paid on (about) the same two days of the month = twice a month, else every other week
        if len(dates) >= 3 and len({min(d, 28) // 4 for d in days}) <= 3 and len({d.weekday() for d in dates[-4:]}) > 1:
            return "semimonthly", 15
        return "biweekly", 14
    if 26 <= g <= 35:
        return "monthly", 30
    return None


def _project(last: date, freq: str, start: date, end: date, history: list[date]) -> list[date]:
    out = []
    if freq == "weekly" or freq == "biweekly":
        step = 7 if freq == "weekly" else 14
        d = last + timedelta(days=step)
        while d <= end:
            if d >= start:
                out.append(d)
            d += timedelta(days=step)
    elif freq == "semimonthly":
        days = sorted({min(x.day, 28) for x in history[-4:]})
        lo = days[0]
        hi = days[-1] if days[-1] - lo >= 10 else min(lo + 15, 28)
        m = start.replace(day=1)
        while m <= end:
            for dd in (lo, hi):
                last_day = (add_months(m, 1) - timedelta(days=1)).day
                d = m.replace(day=min(dd if dd < 28 else last_day, last_day))
                if start <= d <= end and d > last:
                    out.append(d)
            m = add_months(m, 1)
    else:
        d = add_months(last, 1)
        while d <= end:
            if d >= start:
                out.append(d)
            d = add_months(d, 1)
    return sorted(set(out))


def _weekend(d: date) -> date:
    """Deposits due on a weekend usually land the Friday before."""
    return d - timedelta(days=d.weekday() - 4) if d.weekday() >= 5 else d


def threshold_key(book: str) -> str:
    return "low_balance_house" if book == "house" else "low_balance"  # the House line is shared by both people


def house_outlook(db: Session, today: date) -> dict:
    """For the House account: what each person usually puts in vs their usual share of the bills
    (last three full months, from the settle-up), and the next 30 days of bills."""
    from . import house as house_mod
    from .stats import add_months
    months = [add_months(today.replace(day=1), -i) for i in (3, 2, 1)]
    sums = [house_mod.month_summary(db, m.year, m.month) for m in months]
    people = sums[-1]["people"] if sums else {"a": "Person A", "b": "Person B"}
    out = {"people": people, "months": [m.strftime("%b") for m in months], "per_person": {}}
    for k in ("a", "b"):
        share = sum(float(x["share"][k]) for x in sums) / max(1, len(sums))
        put = sum(float(x["contributed"][k]) for x in sums) / max(1, len(sums))
        out["per_person"][k] = {"name": people[k], "usual_share": round(share, 2), "usual_in": round(put, 2),
                                "gap": round(put - share, 2)}
    out["usual_bills"] = round(sum(float(x["total"]) for x in sums) / max(1, len(sums)), 2)
    return out


def build(db: Session, book: str, account_id: int | None = None, today: date | None = None, days: int = DAYS) -> dict:
    today = today or date.today()
    accts = checking_accounts(db, book)
    if not accts:
        return {"accounts": [], "events": [], "days": [], "low": None}
    acct = next((a for a in accts if a.id == account_id), accts[0])
    end = today + timedelta(days=days)
    hist = list(db.scalars(select(Transaction).where(
        Transaction.account_id == acct.id, Transaction.duplicate_of.is_(None), Transaction.pending.is_(False),
        Transaction.parent_id.is_(None),  # a split charge left the account once, whole
        Transaction.posted >= today - timedelta(days=200)).order_by(Transaction.posted)))
    events: list[dict] = []
    recurring_ids: set[int] = set()

    # 1. regular deposits (paychecks, contributions, transfers in)
    ins = defaultdict(list)
    for t in hist:
        if t.amount > 0:
            ins[_norm(t.payee or t.description)].append(t)
    for key, txs in ins.items():
        dates = sorted({t.posted for t in txs})
        s = _series(dates)
        if not s or len(dates) < 2 or (today - dates[-1]).days > s[1] * 2.2:
            continue
        amt = Decimal(median([t.amount for t in txs[-3:]]))
        if amt < 25:
            continue
        recurring_ids.update(t.id for t in txs)
        cat = txs[-1].category
        kind = "payday" if (cat and cat.kind == "income") or re.search(r"payroll|salary|direct dep|dir dep|paycheck|pay\b", key) else "deposit"
        for d in _project(dates[-1], s[0], today + timedelta(days=1), end, dates):
            events.append({"date": _weekend(d).isoformat(), "name": txs[-1].payee or txs[-1].description, "amount": float(amt),
                           "kind": kind, "frequency": s[0]})

    # 2. regular bills paid from this account (from Bills & subscriptions)
    for r in detect(db, book, today):
        if r["ended"] or r["key"].startswith("bill:"):
            continue
        # only series whose charges hit this account
        last_tx = next((t for t in reversed(hist) if t.amount < 0 and _norm(t.payee or t.description) in r["key"]), None)
        if last_tx is None:
            continue
        for t in hist:
            if t.amount < 0 and _norm(t.payee or t.description) in r["key"]:
                recurring_ids.add(t.id)
        freq = r["frequency"]
        d = date.fromisoformat(r["next_due"])
        while d <= end:
            if d > today:
                events.append({"date": d.isoformat(), "name": r["name"], "amount": -r["amount"],
                               "kind": "subscription" if r["kind"] == "subscription" else "bill", "frequency": freq})
            d = add_months(d, {"monthly": 1, "quarterly": 3, "yearly": 12}.get(freq, 1)) if freq != "weekly" else d + timedelta(days=7)
    # bills typed in by hand count against the main checking account
    if acct.id == accts[0].id:
        from .models import Bill
        for b in db.scalars(select(Bill).where(Bill.book == book)):
            if book == "personal" and b.owner_id != acct.owner_id:
                continue
            d = manual_next(b, today)
            while d <= end:
                if d > today:
                    events.append({"date": d.isoformat(), "name": b.name, "amount": -float(b.amount), "kind": "bill",
                                   "frequency": f"every {b.every_months} mo"})
                d = add_months(d, max(1, b.every_months))

    # 3. credit card payments from this account: usual day of the month, about what's owed now
    cards = {a.id: a for a in db.scalars(select(Account).where(account_clause(Account, book), Account.type == "credit",
                                                                Account.hidden.is_(False)))}
    pays = defaultdict(list)
    for t in hist:
        if t.amount < 0 and (CARD_WORDS.search(f"{t.payee} {t.description}") and
                             (t.category is None or t.category.kind == "transfer" or "card" in (t.category.name or "").lower()
                              or "transfer" in (t.category.name or "").lower())):
            pays[_norm(t.payee or t.description)].append(t)
    used_cards = set()
    for key, txs in pays.items():
        recurring_ids.update(t.id for t in txs)
        if (today - txs[-1].posted).days > 75:
            continue
        day = int(median([t.posted.day for t in txs]))
        if "zelle" in key or "venmo" in key:
            continue
        if len({t.posted.strftime("%Y-%m") for t in txs}) < 2:
            continue  # a one-off, not a card you pay every month

        def names(c: Account) -> set[str]:
            text = _norm(f"{c.institution or ''} {c.name}")
            out = {w for w in text.split() if len(w) > 3 and w not in ("card", "credit", "imported", "from", "rewards", "cash", "preferred")}
            for a, b in ALIASES.items():
                if a in text:
                    out.add(b.split()[0])
            return out
        card = next((c for c in cards.values() if c.id not in used_cards and any(w in key for w in names(c))), None)
        usual = float(median([-t.amount for t in txs[-3:]]))
        if card:
            used_cards.add(card.id)
            label = f"{card.label} payment"
        else:
            label = txs[-1].payee or txs[-1].description
        m = today.replace(day=1)
        first = True
        for _ in range(3):
            last_day = (add_months(m, 1) - timedelta(days=1)).day
            d = m.replace(day=min(day, last_day))
            if today < d <= end:
                # the next payment is about what you owe on the card now; after that, what you usually pay
                owed = abs(float(card.balance or 0)) if (card and first and abs(float(card.balance or 0)) >= 1) else usual
                if owed >= 1:
                    events.append({"date": d.isoformat(), "name": label, "amount": -round(owed, 2), "kind": "card",
                                   "frequency": "monthly", "estimate": True})
                first = False
            m = add_months(m, 1)

    # 4. everyday debit spending, spread out
    window = [t for t in hist if t.posted >= today - timedelta(days=90) and t.amount < 0 and t.id not in recurring_ids
              and not (t.category and t.category.kind == "transfer")]
    daily = float(sum(-t.amount for t in window)) / 90 if window else 0.0

    # walk the days
    start_bal = float(acct.balance or 0)
    by_day = defaultdict(list)
    for e in events:
        by_day[e["date"]].append(e)
    bal, rows, low = start_bal, [], None
    for i in range(1, days + 1):
        d = today + timedelta(days=i)
        ev = sorted(by_day.get(d.isoformat(), []), key=lambda e: e["amount"])
        bal += sum(e["amount"] for e in ev) - daily
        rows.append({"date": d.isoformat(), "balance": round(bal, 2), "events": ev})
        if low is None or bal < low["balance"]:
            low = {"date": d.isoformat(), "balance": round(bal, 2)}
    threshold = float(settings_store.get(db, threshold_key(book)) or 200)
    first_dip = next((r for r in rows if r["balance"] < threshold), None)
    next_pay = None
    if first_dip:
        next_pay = next((r for r in rows if r["date"] > first_dip["date"] and any(e["kind"] == "payday" for e in r["events"])), None)
    extra = {}
    if book == "house":
        try:
            extra["house"] = house_outlook(db, today)
            nxt = [e for e in events if e["date"] <= (today + timedelta(days=30)).isoformat()]
            extra["house"]["next30"] = {"bills": round(-sum(e["amount"] for e in nxt if e["amount"] < 0), 2),
                                        "coming_in": round(sum(e["amount"] for e in nxt if e["amount"] > 0), 2)}
        except Exception:  # noqa: BLE001
            pass
    return {
        **extra, "book": book,
        "account": {"id": acct.id, "name": acct.label, "balance": start_bal,
                    "as_of": acct.balance_date.isoformat() if acct.balance_date else None},
        "accounts": [{"id": a.id, "name": a.label, "balance": float(a.balance or 0)} for a in accts],
        "today": today.isoformat(), "daily_spending": round(daily, 2), "threshold": threshold,
        "events": sorted(events, key=lambda e: (e["date"], e["amount"])), "days": rows, "low": low,
        "dip": {"date": first_dip["date"], "balance": first_dip["balance"],
                "payday": next_pay["date"] if next_pay else None} if first_dip else None,
    }


def warn(db: Session, today: date, client=None) -> bool:
    """Phone alert, once per dip, when a checking account is headed below the low-balance line within 14 days."""
    from .notify import _raw, push
    if _raw(db, "notify_lowbal") == "false":
        return False
    from . import access
    books = ("personal", "house") if access.HOUSE.get() else ("personal",)
    for book in books:
        for a in checking_accounts(db, book)[:2]:
            r = build(db, book, a.id, today, days=14)
            dip = r.get("dip")
            if not dip:
                continue
            key = f"lowbal:{a.id}:{dip['date']}"
            link = "/calendar?book=house" if book == "house" else "/calendar"
            if settings_store.get(db, "last_lowbal") == key:
                continue
            settings_store.put(db, "last_lowbal", key)
            db.commit()
            d = date.fromisoformat(dip["date"])
            pay = f" before payday on {md(date.fromisoformat(dip['payday']))}" if dip.get("payday") else ""
            return push(db, f"{a.label} may run low",
                        f"{a.label} dips to ${dip['balance']:,.0f} on {wmd(d)}{pay}. "
                        f"{'The House' if book == 'house' else 'Your'} low-balance line is ${r['threshold']:,.0f}.", link=link, tags="warning", priority=4, client=client)
    return False
