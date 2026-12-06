"""Unusual charges: things worth a second look, found by plain rules on your own history (no AI, nothing sent out).

  big_for_payee    much more than you usually pay this payee (needs 3+ earlier charges)
  new_payee_large  a first-ever payee with a large charge
  double_charge    the same payee and amount twice within 2 days (and not already marked as a duplicate)
  price_up         a regular monthly charge that went up (subscriptions, bills)

Each finding can be marked "This is fine". Phone alerts are opt-in (Settings -> Notifications)."""
import json
import statistics
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from . import settings_store
from .datefmt import md
from .recurring import _norm
from .stats import book_transactions, classify

LOOK_BACK = 45     # days of new charges to check
HISTORY = 400      # days of history to compare against


def _ok(db: Session) -> set[str]:
    try:
        return set(json.loads(settings_store.get(db, "anomaly_ok") or "[]"))
    except ValueError:
        return set()


def _row(t) -> dict:
    return {"id": t.id, "posted": t.posted.isoformat(), "amount": float(-t.amount), "payee": t.payee or t.description,
            "account": t.account.label if t.account else "", "category": t.category.name if t.category else None}


def find(db: Session, book: str, today: date | None = None, include_ok: bool = False) -> list[dict]:
    today = today or date.today()
    since = today - timedelta(days=LOOK_BACK)
    txs = [t for t in book_transactions(db, book, today - timedelta(days=HISTORY), today + timedelta(days=1))
           if t.amount < 0 and classify(t, book) == "expense" and t.source not in ("grid", "import")]
    by_payee: dict[str, list] = defaultdict(list)
    for t in sorted(txs, key=lambda t: (t.posted, t.id)):
        by_payee[_norm(t.payee or t.description)].append(t)
    big = Decimal(str(settings_store.get(db, "large_charge") or 250))
    ok = _ok(db)
    out: list[dict] = []

    def add(kind: str, rows: list, why: str, score: float):
        fid = f"{kind}:" + ",".join(str(r.id) for r in rows)
        if fid in ok and not include_ok:
            return
        out.append({"id": fid, "kind": kind, "why": why, "rows": [_row(r) for r in rows], "score": round(score, 2),
                    "posted": max(r.posted for r in rows).isoformat(), "amount": float(-rows[-1].amount), "ok": fid in ok})

    for key, rows in by_payee.items():
        if not key:
            continue
        for i, t in enumerate(rows):
            if t.posted < since:
                continue
            amt = -t.amount
            before = [-r.amount for r in rows[:i]]
            name = t.payee or t.description
            # the same charge twice
            # (not for places you buy from almost daily - a cafeteria, a coffee shop)
            routine = sum(1 for r in rows if 0 <= (t.posted - r.posted).days <= 60) >= 8
            twin = next((r for r in rows[:i] if r.amount == t.amount and 0 <= (t.posted - r.posted).days <= 1), None)
            if twin is not None and amt >= 15 and not routine:
                add("double_charge", [twin, t], f"{name} charged ${amt:,.2f} twice ({md(twin.posted)} and {md(t.posted)}).", 3.0)
                continue
            if len(before) >= 3:
                med = Decimal(str(statistics.median(before)))
                mad = Decimal(str(statistics.median([abs(b - med) for b in before]))) or med * Decimal("0.1")
                if amt >= med * Decimal("1.8") and amt - med >= max(Decimal("40"), mad * 3):
                    add("big_for_payee", [t], f"${amt:,.2f} at {name} - you usually spend about ${med:,.0f} there.",
                        float(amt / med) if med else 2.0)
                    continue
                # a regular monthly charge that went up
                last3 = before[-3:]
                gaps = [(rows[i - k].posted - rows[i - k - 1].posted).days for k in (1, 2)] if i >= 3 else []
                monthly = len(gaps) == 2 and all(24 <= g <= 38 for g in gaps) and 24 <= (t.posted - rows[i - 1].posted).days <= 38
                if monthly and not routine and max(last3) - min(last3) <= Decimal("0.02") * max(last3) + Decimal("0.01"):
                    prev = last3[-1]
                    if amt > prev + Decimal("0.99") and amt <= prev * Decimal("1.8") and (amt - prev) / prev >= Decimal("0.04"):
                        add("price_up", [t], f"{name} went up from ${prev:,.2f} to ${amt:,.2f} "
                                             f"(+{(amt - prev) / prev * 100:.0f}%).", 1.5)
                        continue
            elif not before and amt >= big:
                add("new_payee_large", [t], f"${amt:,.2f} at {name} - the first charge from them.", float(amt / big))
    out.sort(key=lambda f: (f["posted"], f["score"]), reverse=True)
    return out


def dismiss(db: Session, fid: str, undo: bool = False) -> None:
    ok = _ok(db)
    (ok.discard if undo else ok.add)(fid)
    settings_store.put(db, "anomaly_ok", json.dumps(sorted(ok)[-2000:]))
    db.commit()


def alert(db: Session, today: date, client=None) -> int:
    """Push new unusual charges from the last 3 days (once each), when the person turned these alerts on."""
    from .notify import _raw, notify
    if _raw(db, "notify_enabled") != "true" or (settings_store.get(db, "notify_anomaly") or "false") != "true":
        return 0
    sent = 0
    for book in ("personal",):
        for f in find(db, book, today):
            if (today - date.fromisoformat(f["posted"])).days > 3:
                continue
            title = {"double_charge": "Possible double charge", "big_for_payee": "Bigger charge than usual",
                     "price_up": "A regular charge went up", "new_payee_large": "Large charge from a new payee"}[f["kind"]]
            sent += notify(db, f"anomaly:{f['id']}", title, f["why"], "/", "anomaly", "mag", 3, client=client)
    return sent
