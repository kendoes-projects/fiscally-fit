"""Growth & returns: how much you put into your investments, what they're worth now, and how much of that is growth.

For any stretch of time (this month, this year, 1/3/5/10 years, everything, or your own dates), per account, per kind
of investment (stocks, bonds, crypto…) and per kind of account (retirement, HSA, taxable…):

    gain        = value at the end - value at the start - (money put in - money taken out)
    return %    = gain / (value at the start + money put in, each deposit counted for the share of the time it
                  was invested)            <- the "Modified Dietz" money-weighted return
    per year %  = the return spread evenly over the years, when the stretch is longer than a year
    growth share = gain / (value at the start + everything put in): how much of what you invested is growth

Balances come from the daily balance history (bank syncs, typed balances and imported history). Money in and out
comes from the account's transactions, minus dividends/interest/fees (those are returns), plus contributions typed
in or imported for years before the app had the transactions. Estimates to plan with, not investment advice."""
from __future__ import annotations

import csv
import io
import json
import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from .access import account_clause
from .models import Account, BalanceSnapshot, InvestmentFlow, Transaction
from .stats import add_months
from .wealth import RETIREMENT, RETURN_WORDS, TAX_TYPES

ASSET_CLASSES = {"stocks": "Stocks & stock funds", "bonds": "Bonds & bond funds", "crypto": "Crypto",
                 "cash": "Cash & money market", "real_estate": "Real estate (REITs)", "other": "Other"}
PERIODS = {"1m": "This month", "ytd": "This year", "12m": "Last 12 months", "3y": "3 years", "5y": "5 years",
           "10y": "10 years", "all": "Everything"}
CRYPTO_WORDS = re.compile(r"coinbase|crypto|bitcoin|\bbtc\b|ethereum|kraken|gemini|binance", re.I)


# ---------------------------------------------------------------- accounts and what they hold

def investment_accounts(db: Session) -> list[Account]:
    return [a for a in db.scalars(select(Account).where(account_clause(Account, "personal"), Account.hidden.is_(False)))
            if a.type == "investment" or a.tax_type or a.asset_class]


def mix(a: Account) -> dict[str, float]:
    """Share of the account in each kind of investment (fractions adding up to 1)."""
    if a.asset_class == "mix" and a.asset_mix:
        try:
            raw = {k: float(v) for k, v in json.loads(a.asset_mix).items() if k in ASSET_CLASSES and float(v) > 0}
        except (ValueError, TypeError, AttributeError):
            raw = {}
        total = sum(raw.values())
        if total > 0:
            return {k: v / total for k, v in raw.items()}
    if a.asset_class in ASSET_CLASSES:
        return {a.asset_class: 1.0}
    if CRYPTO_WORDS.search(f"{a.label} {a.institution or ''}"):
        return {"crypto": 1.0}
    return {"unset": 1.0}


def account_kind(a: Account) -> tuple[str, str]:
    if a.tax_type in RETIREMENT:
        return "retirement", "Retirement (IRA, 401(k))"
    if a.tax_type == "hsa":
        return "hsa", "HSA"
    if a.tax_type == "529":
        return "529", "529 college"
    if mix(a).get("crypto") == 1.0:
        return "crypto", "Crypto accounts"
    return "taxable", "Taxable investing"


def set_holdings(db: Session, a: Account, asset_class: str | None, asset_mix: dict | None) -> None:
    if asset_class not in (*ASSET_CLASSES, "mix", None, ""):
        raise ValueError("Unknown kind of investment")
    if asset_class == "mix":
        clean = {k: round(float(v), 1) for k, v in (asset_mix or {}).items() if k in ASSET_CLASSES and float(v or 0) > 0}
        if not clean:
            raise ValueError("Give at least one percentage for the mix")
        a.asset_mix = json.dumps(clean)
    else:
        a.asset_mix = None
    a.asset_class = asset_class or None
    db.commit()


# ---------------------------------------------------------------- balances and money in/out

def _snaps(db: Session, a: Account) -> list[tuple[date, float]]:
    rows = [(s.date, float(s.balance)) for s in
            db.scalars(select(BalanceSnapshot).where(BalanceSnapshot.account_id == a.id).order_by(BalanceSnapshot.date))]
    if a.balance is not None and a.balance_date and (not rows or rows[-1][0] < a.balance_date):
        rows.append((a.balance_date, float(a.balance)))
    return rows


def _bal_on(snaps: list[tuple[date, float]], day: date) -> float | None:
    best = None
    for d, b in snaps:
        if d > day:
            break
        best = b
    return best


def _flows(db: Session, a: Account) -> list[tuple[date, float]]:
    out = [(t.posted, float(t.amount)) for t in db.scalars(
        select(Transaction).where(Transaction.account_id == a.id, Transaction.pending.is_(False),
                                  Transaction.duplicate_of.is_(None)))
        if not RETURN_WORDS.search(f"{t.payee} {t.description or ''}")]
    out += [(f.date, float(f.amount)) for f in db.scalars(select(InvestmentFlow).where(InvestmentFlow.account_id == a.id))]
    return sorted(out)


def _measure(snaps, flows, start: date, end: date) -> dict | None:
    """One account over (start, end]. Starts later if the account's history does."""
    if not snaps:
        return None
    b0 = _bal_on(snaps, start)
    eff = start
    if b0 is None:  # history begins inside the stretch: start from the first known balance
        first = next(((d, b) for d, b in snaps if start < d <= end), None)
        if first is None:
            return None
        eff, b0 = first
    b1 = _bal_on(snaps, end)
    if b1 is None:
        return None
    days = max((end - eff).days, 1)
    inside = [(d, v) for d, v in flows if eff < d <= end]
    put_in = sum(v for _, v in inside if v > 0)
    taken = -sum(v for _, v in inside if v < 0)
    net = put_in - taken
    weighted = sum(v * (end - d).days / days for d, v in inside)
    gain = b1 - b0 - net
    base = b0 + weighted
    return {"start": eff, "days": days, "start_value": b0, "put_in": put_in, "taken_out": taken, "end_value": b1,
            "gain": gain, "base": base, "invested": b0 + put_in}


def _summary(parts: list[dict], start: date, end: date) -> dict:
    sv = sum(p["start_value"] for p in parts)
    put = sum(p["put_in"] for p in parts)
    took = sum(p["taken_out"] for p in parts)
    ev = sum(p["end_value"] for p in parts)
    gain = sum(p["gain"] for p in parts)
    base = sum(p["base"] for p in parts)
    invested = sum(p["invested"] for p in parts)
    days = max((p["days"] for p in parts), default=max((end - start).days, 1))
    ret = gain / base if base > 0 else None
    annual = None
    if ret is not None and days > 366 and ret > -1:
        annual = (1 + ret) ** (365.25 / days) - 1
    since = min((p["start"] for p in parts), default=start)
    return {"start_value": round(sv, 2), "put_in": round(put, 2), "taken_out": round(took, 2), "end_value": round(ev, 2),
            "gain": round(gain, 2), "return_pct": round(ret * 100, 2) if ret is not None else None,
            "annual_pct": round(annual * 100, 2) if annual is not None else None,
            "growth_share_pct": round(gain / invested * 100, 2) if invested > 0 else None,
            "since": since.isoformat(), "partial": since > start}


def _scale(m: dict, f: float) -> dict:
    return {k: (v * f if isinstance(v, float) else v) for k, v in m.items()}


# ---------------------------------------------------------------- the report

def bounds(period: str, today: date, first: date | None, start: str | None = None, end: str | None = None
           ) -> tuple[date, date]:
    if period == "custom" and start:
        s, e = date.fromisoformat(start), date.fromisoformat(end) if end else today
        return (s - timedelta(days=1), min(e, today))
    years = {"3y": 3, "5y": 5, "10y": 10}
    if period == "1m":
        s = today.replace(day=1) - timedelta(days=1)
    elif period == "ytd":
        s = date(today.year, 1, 1) - timedelta(days=1)
    elif period == "12m":
        s = add_months(today, -12)
    elif period in years:
        s = add_months(today, -12 * years[period])
    else:  # everything
        s = (first or today) - timedelta(days=1)
    return s, today


def report(db: Session, period: str = "12m", start: str | None = None, end: str | None = None,
           today: date | None = None) -> dict:
    today = today or date.today()
    accts = investment_accounts(db)
    data = {a.id: (_snaps(db, a), _flows(db, a)) for a in accts}
    first = min((s[0][0] for s, _ in data.values() if s), default=None)
    s, e = bounds(period, today, first, start, end)

    from . import holdings
    held = holdings.mixes(db, accts)
    rows, by_asset, by_kind = [], defaultdict(list), defaultdict(list)
    kind_names: dict[str, str] = {}
    for a in accts:
        m = _measure(data[a.id][0], data[a.id][1], s, e)
        if m is None:
            continue
        summ = _summary([m], s, e)
        k, kname = account_kind(a)
        kind_names[k] = kname
        by_kind[k].append(m)
        split = held.get(a.id) or mix(a)  # the brokerage's holdings beat the split typed on the account
        for cls, share in split.items():
            by_asset[cls].append(_scale(m, share))
        rows.append({"id": a.id, "name": a.label, "institution": a.institution,
                     "tax_label": TAX_TYPES.get(a.tax_type or "", ""), "kind": kname,
                     "asset_class": a.asset_class, "asset_mix": json.loads(a.asset_mix) if a.asset_mix else None,
                     "holds": " / ".join(f"{ASSET_CLASSES.get(c, 'Not set')}{'' if v == 1 else f' {round(v * 100)}%'}"
                                         for c, v in split.items()), **summ})

    all_parts = [m for ms in by_kind.values() for m in ms]
    total = _summary(all_parts, s, e) if all_parts else None
    asset_rows = [{"key": c, "name": ASSET_CLASSES.get(c, "Not set yet"), **_summary(ms, s, e)}
                  for c, ms in sorted(by_asset.items(), key=lambda kv: -sum(m["end_value"] for m in kv[1]))]
    kind_rows = [{"key": k, "name": kind_names[k], **_summary(ms, s, e)}
                 for k, ms in sorted(by_kind.items(), key=lambda kv: -sum(m["end_value"] for m in kv[1]))]

    return {"period": period, "periods": PERIODS, "start": (s + timedelta(days=1)).isoformat(), "end": e.isoformat(),
            "first": first.isoformat() if first else None, "total": total, "accounts": rows,
            "by_asset": asset_rows, "by_kind": kind_rows, "series": _series(accts, data, s, e),
            "years": _years(accts, data, s, e), "asset_classes": ASSET_CLASSES, "holdings": holdings.top(db, accts)}


def _series(accts, data, s: date, e: date) -> list[dict]:
    """Value vs money you put in, at month ends (quarter ends past 3 years)."""
    span_months = (e.year - s.year) * 12 + e.month - s.month
    step = 1 if span_months <= 36 else 3
    points, m = [], s
    while True:
        m = min(m, e)
        points.append(m)
        if m >= e:
            break
        nxt = add_months(m.replace(day=1), step + 1) - timedelta(days=1)
        m = nxt
    out = []
    for p in points:
        value = invested = 0.0
        known = False
        for a in accts:
            snaps, flows = data[a.id]
            mm = _measure(snaps, flows, s, p) if p > s else None
            b = _bal_on(snaps, p)
            if b is None:
                continue
            known = True
            value += b
            invested += (mm["start_value"] + mm["put_in"] - mm["taken_out"]) if mm else b
        if known:
            out.append({"date": p.isoformat(), "label": p.strftime("%b %y"), "value": round(value, 2),
                        "invested": round(invested, 2), "growth": round(value - invested, 2)})
    return out


def _years(accts, data, s: date, e: date) -> list[dict]:
    """Calendar years inside the stretch (oldest first), each measured on its own."""
    out = []
    for y in range(s.year + (1 if s.month == 12 and s.day == 31 else 0), e.year + 1):
        ys, ye = max(date(y - 1, 12, 31), s), min(date(y, 12, 31), e)
        if ye <= ys:
            continue
        parts = [m for a in accts if (m := _measure(data[a.id][0], data[a.id][1], ys, ye)) and m["start"] < ye]
        if parts:
            out.append({"year": y, "to_date": ye < date(y, 12, 31), **_summary(parts, ys, ye)})
    return out


# ---------------------------------------------------------------- history from before the app

HISTORY_TEMPLATE = (
    "account,date,balance,contributed\n"
    "Roth IRA,2016-12-31,5500,5500\n"
    "Roth IRA,2017-12-31,12100,5500\n"
    "Roth IRA,2018-12-31,16900,5500\n"
    "Brokerage,2020-06-30,2000,2000\n"
)


def import_history(db: Session, text: str) -> dict:
    """CSV rows of account, date, balance and/or contributed. 'balance' is the value on that date; 'contributed' is
    money put in since the row before (negative for money taken out). Accounts are matched by name."""
    accts = {a.label.strip().lower(): a for a in investment_accounts(db)}
    rows = list(csv.DictReader(io.StringIO(text.lstrip("﻿"))))
    added = {"balances": 0, "contributions": 0}
    unknown: set[str] = set()

    def money(v: str | None) -> Decimal | None:
        v = re.sub(r"[^\d.\-]", "", v or "")
        return Decimal(v) if v not in ("", "-", ".") else None

    for r in rows:
        r = {(k or "").strip().lower(): (v or "").strip() for k, v in r.items()}
        a = accts.get(r.get("account", "").lower())
        if a is None:
            if r.get("account"):
                unknown.add(r["account"])
            continue
        try:
            d = date.fromisoformat(r.get("date", ""))
        except ValueError:
            continue
        bal = money(r.get("balance"))
        if bal is not None:
            snap = db.scalar(select(BalanceSnapshot).where(BalanceSnapshot.account_id == a.id, BalanceSnapshot.date == d))
            if snap:
                snap.balance = bal
            else:
                db.add(BalanceSnapshot(account_id=a.id, date=d, balance=bal))
            added["balances"] += 1
        put = money(r.get("contributed") or r.get("contribution") or r.get("put in"))
        if put:
            db.add(InvestmentFlow(account_id=a.id, date=d, amount=put, note="imported"))
            added["contributions"] += 1
    db.commit()
    return {**added, "unknown_accounts": sorted(unknown)}


def add_entry(db: Session, a: Account, day: date, balance: float | None, contributed: float | None) -> None:
    if balance is not None:
        snap = db.scalar(select(BalanceSnapshot).where(BalanceSnapshot.account_id == a.id, BalanceSnapshot.date == day))
        if snap:
            snap.balance = Decimal(str(balance))
        else:
            db.add(BalanceSnapshot(account_id=a.id, date=day, balance=Decimal(str(balance))))
    if contributed:
        db.add(InvestmentFlow(account_id=a.id, date=day, amount=Decimal(str(contributed)), note="typed in"))
    db.commit()
