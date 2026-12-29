"""Safe to spend: how much extra you can spend from checking before the next paycheck without dropping below your
low-balance line.

It reuses the Bills & paydays projection (cashcal.build), which already walks the balance forward day by day with
paychecks, bills, card payments and your usual everyday spending. So this is money ON TOP of your usual spending:

    safe = max(0, lowest projected balance before the paycheck - low-balance line - set-aside hold)

It's a guide, not your bank's available balance: bank data arrives a few times a day at most, card purchases you make now are
paid later, and estimated card payments can be off."""
from datetime import date, timedelta

from sqlalchemy.orm import Session

from . import cashcal, settings_store
from .datefmt import md, wmd

HORIZONS = {"payday": None, "7": 7, "14": 14, "30": 30}


def prefs(db: Session) -> dict:
    return {"horizon": settings_store.get(db, "sts_horizon") or "payday",
            "hold_set_asides": (settings_store.get(db, "sts_hold") or "true") == "true"}


def save_prefs(db: Session, body: dict) -> dict:
    if body.get("horizon") in HORIZONS:
        settings_store.put(db, "sts_horizon", body["horizon"])
    if "hold_set_asides" in body:
        settings_store.put(db, "sts_hold", "true" if body["hold_set_asides"] else "false")
    db.commit()
    return prefs(db)


def _set_aside_hold(db: Session, today: date) -> tuple[float, list[dict]]:
    """This month's set-aside savings: money you've promised to put away, so it isn't free to spend."""
    try:
        from .set_asides import listing
        items = listing(db, "personal", today)["items"]
    except Exception:  # noqa: BLE001 - set-asides are optional
        return 0.0, []
    keep = [i for i in items if (i.get("monthly") or 0) > 0]
    return round(sum(float(i["monthly"]) for i in keep), 2), [{"name": i["name"], "amount": float(i["monthly"])} for i in keep]


def compute(db: Session, account_id: int | None = None, horizon: str | None = None, today: date | None = None) -> dict:
    today = today or date.today()
    p = prefs(db)
    horizon = horizon if horizon in HORIZONS else p["horizon"]
    cal = cashcal.build(db, "personal", account_id, today=today, days=45)
    if not cal.get("days"):
        return {"ready": False, "reason": "No checking account yet. Connect one to see what's safe to spend."}
    days = cal["days"]
    payday = next((r["date"] for r in days if any(e["kind"] == "payday" for e in r["events"])), None)
    if horizon == "payday" and payday:
        end = date.fromisoformat(payday)
        label = f"until your paycheck on {wmd(end)}"
    else:
        n = HORIZONS.get(horizon) or 14
        end = today + timedelta(days=n)
        label = f"for the next {n} days" + (" (no paycheck found)" if horizon == "payday" else "")
    window = []
    for r in days:
        d = date.fromisoformat(r["date"])
        if d > end:
            break
        bal = r["balance"]
        if d == end and horizon == "payday" and payday:
            # on payday itself, count the bills but not the paycheck (it may land late in the day)
            bal -= sum(e["amount"] for e in r["events"] if e["kind"] == "payday")
        window.append({"date": r["date"], "balance": round(bal, 2), "events": r["events"]})
    if not window:
        window = [{"date": days[0]["date"], "balance": days[0]["balance"], "events": days[0]["events"]}]
    low = min(window, key=lambda r: r["balance"])
    line = float(cal["threshold"])
    hold, held = _set_aside_hold(db, today) if p["hold_set_asides"] else (0.0, [])
    raw = low["balance"] - line - hold
    safe = max(0.0, round(raw, 2))
    n_days = max(1, (date.fromisoformat(window[-1]["date"]) - today).days)
    as_of = cal["account"].get("as_of")
    age = (today - date.fromisoformat(as_of)).days if as_of else None
    warnings = []
    if age is None:
        warnings.append("This account's balance date is unknown.")
    elif age >= 3:
        warnings.append(f"The balance is {age} days old - sync to refresh it.")
    if any(e.get("estimate") for r in window for e in r["events"]):
        warnings.append("Card payments are estimates (what you owe now, or what you usually pay).")
    if horizon == "payday" and not payday:
        warnings.append("No paycheck found into this account in the next 45 days.")
    if raw < 0:
        reason = (f"Your balance is projected to reach {_m(low['balance'])} on {md(date.fromisoformat(low['date']))}, "
                  f"below your {_m(line)} line" + (f" plus {_m(hold)} for set-asides" if hold else "") + ".")
    else:
        reason = None
    commitments = [dict(e, date=r["date"]) for r in window for e in r["events"] if e["amount"] < 0]
    return {
        "ready": True, "safe": safe, "per_day": round(safe / n_days, 2), "days": n_days, "label": label,
        "horizon": horizon, "end": window[-1]["date"], "payday": payday,
        "account": cal["account"], "accounts": cal["accounts"], "as_of": as_of, "stale": bool(age is not None and age >= 3),
        "start": cal["account"]["balance"], "lowest": {"date": low["date"], "balance": low["balance"]},
        "line": line, "hold": hold, "held": held, "usual_daily": cal["daily_spending"],
        "bills": round(-sum(e["amount"] for e in commitments), 2), "commitments": commitments[:40],
        "path": [{"date": r["date"], "balance": r["balance"]} for r in window],
        "reason": reason, "warnings": warnings, "prefs": p,
        "confidence": "low" if (age is None or age >= 3) else ("medium" if warnings else "good"),
    }


def _m(x: float) -> str:
    return f"-${-x:,.0f}" if x < 0 else f"${x:,.0f}"
