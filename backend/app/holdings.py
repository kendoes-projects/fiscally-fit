"""What each investment account holds, from the bank sync (Plaid's investments product or SimpleFIN's holdings list).

Each sync replaces the account's holdings. Growth & returns uses them for the split by kind of investment (in place of
the split typed on the account) and for the top holdings table. Values and prices come from the brokerage."""
from __future__ import annotations

import re
from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .models import Account, Holding

# shortcut: guessed from the security type and name; let people set a holding's kind by hand if the guesses miss
_CRYPTO = re.compile(r"crypto|bitcoin|ethereum|\b(btc|eth|sol)\b", re.I)
_CASH = re.compile(r"money market|cash|sweep|treasury bill|\bt-bill", re.I)
_BONDS = re.compile(r"bond|treasur|fixed income|aggregate|municipal|\bmuni\b|\btips\b", re.I)
_REIT = re.compile(r"\breit\b|real estate", re.I)
_STOCK = re.compile(r"stock|equit|index|s&p|\betf\b", re.I)


def classify(kind: str | None, name: str, cash: bool = False) -> str:
    kind, text = (kind or "").lower(), name or ""
    if kind == "cryptocurrency" or _CRYPTO.search(text):
        return "crypto"
    if cash or kind == "cash" or _CASH.search(text):
        return "cash"
    if kind == "fixed income" or _BONDS.search(text):
        return "bonds"
    if _REIT.search(text):
        return "real_estate"
    if kind in ("equity", "etf", "mutual fund") or _STOCK.search(text):
        return "stocks"
    return "unset"  # unknown stays unknown, not stocks


def _dec(v) -> Decimal | None:
    return None if v in (None, "") else Decimal(str(v))


def save(db: Session, acct: Account, rows: list[dict], day: date | None = None) -> int:
    """Replace this account's holdings. rows: symbol, name, asset_class, quantity, value, cost_basis."""
    db.execute(delete(Holding).where(Holding.account_id == acct.id))
    n = 0
    for r in rows:
        if r.get("value") is None:
            continue
        db.add(Holding(account_id=acct.id, symbol=(r.get("symbol") or None) and str(r["symbol"])[:20],
                       name=str(r.get("name") or r.get("symbol") or "Unnamed")[:200], asset_class=r["asset_class"],
                       quantity=r.get("quantity"), value=r["value"], cost_basis=r.get("cost_basis"),
                       as_of=day or date.today()))
        n += 1
    return n


def from_simplefin(db: Session, acct: Account, raw: list[dict]) -> int:
    return save(db, acct, [{"symbol": h.get("symbol"), "name": h.get("description") or h.get("symbol"),
                            "asset_class": classify(None, f"{h.get('description') or ''} {h.get('symbol') or ''}"),
                            "quantity": _dec(h.get("shares")), "value": _dec(h.get("market_value")),
                            "cost_basis": _dec(h.get("cost_basis"))} for h in raw])


def from_plaid(db: Session, resp: dict, by_id: dict[str, Account]) -> int:
    """resp is Plaid's /investments/holdings/get answer."""
    secs = {s["security_id"]: s for s in resp.get("securities") or []}
    per: dict[str, list[dict]] = defaultdict(list)
    for h in resp.get("holdings") or []:
        s = secs.get(h.get("security_id"), {})
        name = s.get("name") or s.get("ticker_symbol") or "Unnamed"
        per[h.get("account_id")].append({
            "symbol": s.get("ticker_symbol"), "name": name,
            "asset_class": classify(s.get("type"), name, bool(s.get("is_cash_equivalent"))),
            "quantity": _dec(h.get("quantity")), "value": _dec(h.get("institution_value")),
            "cost_basis": _dec(h.get("cost_basis"))})
    return sum(save(db, by_id[aid], rows) for aid, rows in per.items() if aid in by_id)


def mixes(db: Session, accts: list[Account]) -> dict[int, dict[str, float]]:
    """{account id: {kind of investment: share}} for accounts that have holdings."""
    tot: dict[int, dict[str, float]] = defaultdict(lambda: defaultdict(float))
    for h in db.scalars(select(Holding).where(Holding.account_id.in_([a.id for a in accts] or [-1]))):
        if h.value > 0:
            tot[h.account_id][h.asset_class] += float(h.value)
    return {aid: {k: v / sum(m.values()) for k, v in m.items()} for aid, m in tot.items()}


def top(db: Session, accts: list[Account], n: int = 10) -> list[dict]:
    names = {a.id: a.label for a in accts}
    rows = list(db.scalars(select(Holding).where(Holding.account_id.in_(list(names) or [-1]))
                           .order_by(Holding.value.desc())))
    total = sum(float(h.value) for h in rows if h.value > 0)
    return [{"symbol": h.symbol, "name": h.name, "asset_class": h.asset_class, "account": names[h.account_id],
             "value": float(h.value), "cost_basis": float(h.cost_basis) if h.cost_basis is not None else None,
             "gain": float(h.value - h.cost_basis) if h.cost_basis is not None else None,
             "share_pct": round(float(h.value) / total * 100, 1) if total else None, "as_of": h.as_of.isoformat()}
            for h in rows[:n]]
