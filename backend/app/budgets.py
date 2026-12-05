"""Monthly budgets and the alerts that go with them (getting close, on pace to go over, over)."""
import calendar
import json
import logging
from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import settings_store
from .access import category_clause, has_house, owner
from .models import Budget, Category, User
from .stats import add_months, book_transactions, classify

log = logging.getLogger(__name__)

# ---------- your half of House spending, counted in your Personal budgets ----------
# House category -> Personal category it counts toward (by name), used until you change the mapping.
HOUSE_DEFAULTS = {
    "food": ["groceries"], "groceries": ["groceries"], "rent": ["housing (to house)", "rent", "housing"],
    "electric": ["housing (to house)", "utilities"], "gas (utility)": ["housing (to house)", "utilities"],
    "water": ["housing (to house)", "utilities"], "internet": ["housing (to house)", "internet", "utilities"],
    "renter's insurance": ["insurance"], "renters insurance": ["insurance"],
    "cat food": ["pets"], "cat supplies": ["pets"], "pet food": ["pets"], "pet supplies": ["pets"], "house supplies": ["shopping"], "phone": ["phone"],
}


def _personal_cats(db: Session) -> list[Category]:
    return list(db.scalars(select(Category).where(category_clause(Category, "personal"))))


def _house_cats(db: Session) -> list[Category]:
    return list(db.scalars(select(Category).where(category_clause(Category, "house"), Category.kind == "expense")))


def house_share_settings(db: Session) -> dict:
    """{"enabled", "map": {house_cat_id: personal_cat_id | None}, "skip_category_id"} with defaults filled in."""
    try:
        saved = json.loads(settings_store.get(db, "house_share") or "{}")
    except ValueError:
        saved = {}
    personal = _personal_cats(db)
    by_name = {c.name.lower(): c for c in personal}
    mapping = {}
    for hc in _house_cats(db) if has_house() else []:
        key = str(hc.id)
        if key in (saved.get("map") or {}):
            v = saved["map"][key]
            mapping[key] = int(v) if v and int(v) in {c.id for c in personal} else None
        else:
            hit = next((by_name[n] for n in HOUSE_DEFAULTS.get(hc.name.lower(), [] if hc.name.lower() == "other" else [hc.name.lower()]) if n in by_name), None)
            mapping[key] = hit.id if hit else None
    skip = saved.get("skip_category_id", "default")
    if skip == "default":
        c = by_name.get("housing (to house)")
        skip = c.id if c else None
    return {"enabled": bool(saved.get("enabled")), "map": mapping, "skip_category_id": skip}


def save_house_share(db: Session, body: dict) -> dict:
    db.info.pop("house_shares", None)
    cur = house_share_settings(db)
    if "enabled" in body:
        cur["enabled"] = bool(body["enabled"])
    if isinstance(body.get("map"), dict):
        for k, v in body["map"].items():
            cur["map"][str(k)] = int(v) if v not in (None, "", 0) else None
    if "skip_category_id" in body:
        v = body["skip_category_id"]
        cur["skip_category_id"] = int(v) if v not in (None, "", 0) else None
    settings_store.put(db, "house_share", json.dumps(cur))
    db.commit()
    return house_share_info(db)


def my_slot(db: Session) -> str | None:
    u = db.get(User, owner())
    return u.house_slot if u is not None and u.house_access and u.house_slot in ("a", "b") else None


def my_share(tx, slot: str) -> Decimal:
    """Your part of one House expense: half when shared, all of it when it's just yours, your % when custom."""
    from .house import split_cost
    shared, a_only, b_only = split_cost(-tx.amount, tx.split or "shared", tx.split_a_pct)
    half = (shared / 2).quantize(Decimal("0.01"))
    if slot == "a":
        return half + a_only
    return (shared - half) + b_only


def house_shares(db: Session, start: date, end: date) -> dict[int, Decimal]:
    """Personal category id -> your share of House spending in [start, end). Cached for the request."""
    cache = db.info.setdefault("house_shares", {})
    key = (owner(), start, end)
    if key not in cache:
        cache[key] = _house_shares(db, start, end)
    return cache[key]


def _house_shares(db: Session, start: date, end: date) -> dict[int, Decimal]:
    cfg = house_share_settings(db)
    slot = my_slot(db)
    if not cfg["enabled"] or not slot or not has_house():
        return {}
    out: dict[int, Decimal] = {}
    for t in book_transactions(db, "house", start, end):
        if classify(t, "house") != "expense" or t.category_id is None:
            continue
        target = cfg["map"].get(str(t.category_id))
        if target:
            out[target] = out.get(target, Decimal("0")) + my_share(t, slot)
    return out


def house_share_info(db: Session) -> dict:
    cfg = house_share_settings(db)
    today = date.today()
    start = today.replace(day=1)
    preview = house_shares(db, start, add_months(start, 1)) if cfg["enabled"] else {}
    pc = {c.id: c.name for c in _personal_cats(db)}
    return {**cfg, "slot": my_slot(db), "house_access": has_house(),
            "house_categories": [{"id": c.id, "name": c.name} for c in sorted(_house_cats(db), key=lambda c: c.name)] if has_house() else [],
            "personal_categories": [{"id": c.id, "name": c.name, "kind": c.kind} for c in sorted(_personal_cats(db), key=lambda c: c.name)],
            "this_month": [{"category": pc.get(k, "?"), "amount": float(v)} for k, v in sorted(preview.items(), key=lambda kv: -kv[1])]}


def visible(db: Session, book: str | None = None) -> list[Budget]:
    out = []
    for b in db.scalars(select(Budget).order_by(Budget.id)):
        if book and b.book != book:
            continue
        if (b.book == "house" and has_house()) or (b.book == "personal" and b.owner_id == owner()):
            out.append(b)
    return out


def _house_month_end(db: Session, b: Budget, so_far: Decimal, start: date) -> float:
    """Your share of House bills by month end. House bills are lumps (rent, utilities), so don't stretch them by
    the day of the month: expect what's in so far, or your usual monthly share if that's more."""
    if b.book != "personal":
        return 0.0
    usual = []
    for i in (1, 2, 3):
        m = add_months(start, -i)
        sh = house_shares(db, m, add_months(m, 1))
        usual.append(sum(sh.values(), Decimal("0")) if b.category_id is None else sh.get(b.category_id, Decimal("0")))
    typical = sorted(usual)[1] if usual else Decimal("0")  # middle of the last three months
    return float(max(so_far, typical))


def spent_in(db: Session, b: Budget, start: date, end: date) -> tuple[Decimal, Decimal]:
    """(total spent, part of it that's your share of House) for one budget between start and end."""
    spent, from_house, skip = Decimal("0"), Decimal("0"), None
    if b.book == "personal":
        shares = house_shares(db, start, end)
        if shares:
            skip = house_share_settings(db)["skip_category_id"]
            from_house = sum(shares.values(), Decimal("0")) if b.category_id is None else shares.get(b.category_id, Decimal("0"))
    for t in book_transactions(db, b.book, start, end):
        if skip and t.category_id == skip:
            continue
        if classify(t, b.book) == "expense" and (b.category_id is None or t.category_id == b.category_id):
            spent += -t.amount
    return spent + from_house, from_house


def _limit_row(db: Session, b: Budget, month: date):
    from .models import BudgetLimit
    return db.scalar(select(BudgetLimit).where(BudgetLimit.budget_id == b.id, BudgetLimit.month == month))


def save_limit(db: Session, b: Budget, month: date, amount: Decimal | None = None) -> None:
    """Remember the limit for a month (today's amount unless given). Keeps any money moved that month."""
    from .models import BudgetLimit
    row = _limit_row(db, b, month)
    if row is None:
        db.add(BudgetLimit(budget_id=b.id, month=month, amount=Decimal(amount if amount is not None else b.amount),
                           moved=Decimal("0")))
    elif amount is not None:
        row.amount = Decimal(amount)


def changed_amount(db: Session, b: Budget, old: Decimal, today: date | None = None) -> None:
    """A budget's amount was edited: last month keeps the old amount, this month gets the new one."""
    this = (today or date.today()).replace(day=1)
    created = (b.created_at.date() if b.created_at else this).replace(day=1)
    prev = add_months(this, -1)
    if created <= prev and _limit_row(db, b, prev) is None:
        save_limit(db, b, prev, old)
    save_limit(db, b, this, b.amount)


def remember_month(db: Session, today: date | None = None) -> int:
    """Make sure every budget has this month's limit saved (run by the 15-minute tick)."""
    from .models import BudgetLimit
    this = (today or date.today()).replace(day=1)
    have = set(db.scalars(select(BudgetLimit.budget_id).where(BudgetLimit.month == this)))
    n = 0
    for b in db.scalars(select(Budget)):
        if b.id not in have:
            save_limit(db, b, this)
            n += 1
    if n:
        db.commit()
    return n


def limit_for(db: Session, b: Budget, month: date) -> tuple[Decimal, str, bool]:
    """The limit that applied in a month: the saved limit for that month (plus money moved in or out), else the
    budget plan stage for that month when the plan manages this category, else today's amount.
    Returns (limit, plan stage name, estimated) - estimated means nothing was saved for that month."""
    row = _limit_row(db, b, month)
    if row is not None:
        return Decimal(row.amount) + Decimal(row.moved or 0), "", False
    if b.book == "personal" and b.category_id:
        try:
            from .budget_plans import current_stage, get_plan, stage_totals
            plan = get_plan(db)
            if b.category_id in set(plan.get("managed") or []):
                st = current_stage(plan, month)
                if st is not None:
                    return Decimal(str(stage_totals(st).get(b.category_id, 0))), st["name"], False
        except Exception:
            log.exception("Budget plan lookup failed")
    return Decimal(b.amount), "", month < date.today().replace(day=1)


def moved_this_month(db: Session, b: Budget, month: date) -> Decimal:
    row = _limit_row(db, b, month)
    return Decimal(row.moved or 0) if row is not None else Decimal("0")


def _cat_spend(db: Session, book: str, month: date) -> dict:
    """category id -> spending in a month (own transactions, House share not included); key None = all spending.
    Cached for the request."""
    cache = db.info.setdefault("cat_spend", {})
    key = (owner(), book, month)
    if key not in cache:
        out: dict = defaultdict(lambda: Decimal("0"))
        skip = house_share_settings(db)["skip_category_id"] if book == "personal" and house_shares(db, month, add_months(month, 1)) else None
        for t in book_transactions(db, book, month, add_months(month, 1)):
            if skip and t.category_id == skip:
                continue
            if classify(t, book) == "expense":
                out[t.category_id] += -t.amount
                out[None] += -t.amount
        cache[key] = out
    return cache[key]


def usual_own(db: Session, b: Budget, start: date) -> Decimal:
    """A usual month of your own spending for this budget: the middle of the last three months (refunds count as 0)."""
    vals = sorted(max(Decimal("0"), _cat_spend(db, b.book, add_months(start, -i)).get(b.category_id, Decimal("0")))
                  for i in (1, 2, 3))
    return vals[1]


def history(db: Session, book: str, months: int = 12, today: date | None = None) -> dict:
    """How each budget did in each past month (and this month so far)."""
    today = today or date.today()
    this = today.replace(day=1)
    first = add_months(this, -(months - 1))
    month_list = [add_months(first, i) for i in range(months)]
    # don't show months before there was any data
    earliest = None
    for t in book_transactions(db, book, first, add_months(this, 1)):
        if earliest is None or t.posted < earliest:
            earliest = t.posted
    if earliest:
        month_list = [m for m in month_list if m >= earliest.replace(day=1)]
    rows = []
    totals = {m: {"limit": Decimal("0"), "spent": Decimal("0")} for m in month_list}
    for b in visible(db, book):
        cat = db.get(Category, b.category_id) if b.category_id else None
        cells, kept, judged, over_total, under_total = [], 0, 0, Decimal("0"), Decimal("0")
        for m in month_list:
            limit, plan, estimated = limit_for(db, b, m)
            spent, house = spent_in(db, b, m, add_months(m, 1))
            current = m == this
            ok = spent <= limit
            if not current and limit > 0:
                judged += 1
                kept += ok
                if ok:
                    under_total += limit - spent
                else:
                    over_total += spent - limit
            if b.category_id is not None:  # "All spending" would double the monthly totals
                totals[m]["limit"] += limit
                totals[m]["spent"] += spent
            cells.append({"month": m.strftime("%Y-%m"), "limit": float(limit), "spent": float(round(spent, 2)),
                          "from_house": float(round(house, 2)), "pct": round(float(spent / limit * 100), 1) if limit else None,
                          "kept": ok, "current": current, "plan": plan, "estimated": estimated,
                          "refund": spent < 0})
        streak = 0
        for c in reversed([c for c in cells if not c["current"] and c["limit"]]):
            if not c["kept"]:
                break
            streak += 1
        rows.append({"id": b.id, "name": cat.name if cat else "All spending", "color": cat.color if cat else "#0091FF",
                     "category_id": b.category_id, "cells": cells, "kept": kept, "judged": judged, "streak": streak,
                     "over_total": float(round(over_total, 2)), "under_total": float(round(under_total, 2)),
                     "avg_spent": float(round(sum((Decimal(str(c["spent"])) for c in cells if not c["current"]), Decimal("0"))
                                              / max(1, len([c for c in cells if not c["current"]])), 2))})
    month_out = []
    for m in month_list:
        cells = [r["cells"][month_list.index(m)] for r in rows if r["category_id"] is not None]
        judged = [c for c in cells if c["limit"]]
        month_out.append({"month": m.strftime("%Y-%m"), "current": m == this,
                          "limit": float(totals[m]["limit"]), "spent": float(round(totals[m]["spent"], 2)),
                          "kept": sum(1 for c in judged if c["kept"]), "count": len(judged)})
    return {"book": book, "months": month_out, "budgets": rows}


def status(db: Session, b: Budget, today: date | None = None) -> dict:
    today = today or date.today()
    start = today.replace(day=1)
    days = calendar.monthrange(today.year, today.month)[1]
    spent = Decimal("0")
    from_house = Decimal("0")
    skip = None
    if b.book == "personal":
        shares = house_shares(db, start, add_months(start, 1))
        if shares:
            skip = house_share_settings(db)["skip_category_id"]
            from_house = sum(shares.values(), Decimal("0")) if b.category_id is None else shares.get(b.category_id, Decimal("0"))
    for t in book_transactions(db, b.book, start, add_months(start, 1)):
        if skip and t.category_id == skip:
            continue  # money you sent to House; your share of what House spent is counted instead
        if classify(t, b.book) == "expense" and (b.category_id is None or t.category_id == b.category_id):
            spent += -t.amount
    spent += from_house
    limit, _plan, _est = limit_for(db, b, start)
    moved = moved_this_month(db, b, start)
    pct = float(spent / limit * 100) if limit else 0.0
    own = spent - from_house
    house_end = _house_month_end(db, b, from_house, start)
    # what's still to come this month, judged by a usual month - so a quiet first week doesn't look like room to spare
    rest = float(usual_own(db, b, start)) * (days - today.day) / days
    floor = float(own) + rest + house_end
    projected = max((float(own) / (today.day / days) if today.day else float(own)) + house_end, floor)
    likely = None
    try:  # learned month-end prediction (how this category usually builds up during a month), when trained
        from . import ml
        model = ml.get(db, b.book, wait=False)
        cat_name = db.get(Category, b.category_id).name if b.category_id else None
        likely = ml.month_end(model, cat_name, float(spent - from_house), today)
        if likely:
            house_part = _house_month_end(db, b, from_house, start)
            for k in ("projected", "low", "high"):
                likely[k] = round(likely[k] + house_part, 2)
            likely["projected"] = round(max(likely["projected"], floor), 2)
            likely["low"] = round(max(likely["low"], float(spent)), 2)
            likely["high"] = round(max(likely["high"], likely["projected"]), 2)
            projected = likely["projected"]
    except Exception:
        log.exception("Learned budget projection failed; using the simple pace")
        likely = None
    if pct >= 100:
        state = "over"
    elif pct >= b.warn_pct:
        state = "near"
    elif today.day >= 7 and projected > float(limit) * 1.05:
        state = "pace"
    elif projected > float(limit) * 1.05:
        state = "watch"  # early in the month, but a usual month runs over this budget (no alert for this one)
    else:
        state = "ok"
    cat = db.get(Category, b.category_id) if b.category_id else None
    return {"id": b.id, "book": b.book, "category_id": b.category_id,
            "name": cat.name if cat else "All spending", "color": cat.color if cat else "#0091FF",
            "amount": float(limit), "spent": float(round(spent, 2)), "left": float(round(limit - spent, 2)),
            "pct": round(pct, 1), "warn_pct": b.warn_pct, "projected": round(projected, 2), "state": state,
            "likely": likely,
            "days_left": days - today.day, "from_house": float(round(from_house, 2)), "moved": float(moved),
            "usual": float(round(usual_own(db, b, start), 2))}


def check_alerts(db: Session, today: date | None = None, client=None) -> int:
    """Notify the current person about their budgets, once per budget, month and level."""
    from .notify import _raw, notify

    if _raw(db, "notify_budget") == "false":
        return 0
    today = today or date.today()
    sent = 0
    for b in visible(db):
        s = status(db, b, today)
        side = "House " if b.book == "house" else ""
        key = f"budget:{b.id}:{today:%Y-%m}:{s['state']}"
        if s["state"] == "over":
            sent += notify(db, key, f"Over budget: {side}{s['name']}",
                           f"${s['spent']:,.2f} of ${s['amount']:,.2f} this month ({s['pct']:.0f}%).",
                           "/budgets", "budget", "rotating_light", 4, client=client)
        elif s["state"] == "near":
            sent += notify(db, key, f"{s['pct']:.0f}% of your {side}{s['name']} budget",
                           f"${s['left']:,.2f} left for the next {s['days_left']} days.",
                           "/budgets", "budget", "warning", 3, client=client)
        elif s["state"] == "pace":
            sent += notify(db, key, f"On pace to go over: {side}{s['name']}",
                           f"${s['spent']:,.2f} so far; at this rate about ${s['projected']:,.0f} by month end "
                           f"(budget ${s['amount']:,.0f}).", "/budgets", "budget", "chart_with_upwards_trend", 3, client=client)
    return sent


# ---------- moving money between budgets for one month ----------

def _moves(db: Session) -> list[dict]:
    try:
        return json.loads(settings_store.get(db, "budget_moves") or "[]")
    except ValueError:
        return []


def move(db: Session, from_id: int, to_id: int, amount, today: date | None = None, note: str = "") -> dict:
    """Shift part of one budget's limit to another for this month only. Next month both go back to normal."""
    month = (today or date.today()).replace(day=1)
    amt = Decimal(str(amount)).quantize(Decimal("0.01"))
    mine = {b.id: b for b in visible(db)}
    src, dst = mine.get(int(from_id)), mine.get(int(to_id))
    if src is None or dst is None or src.id == dst.id:
        raise ValueError("Pick two different budgets of yours")
    if src.book != dst.book:
        raise ValueError("Both budgets have to be on the same side (Personal or House)")
    if src.category_id is None or dst.category_id is None:
        raise ValueError("Money can only move between category budgets, not All spending")
    if amt <= 0:
        raise ValueError("Move more than $0")
    st = status(db, src, today)
    room = Decimal(str(st["amount"])) - Decimal(str(max(st["spent"], 0)))
    if amt > room:
        raise ValueError(f"{st['name']} only has ${max(room, Decimal(0)):,.2f} left this month")
    for b, d in ((src, -amt), (dst, amt)):
        save_limit(db, b, month)
        db.flush()
        row = _limit_row(db, b, month)
        row.moved = Decimal(row.moved or 0) + d
    log_ = _moves(db)
    entry = {"id": (max((m["id"] for m in log_), default=0) + 1), "month": month.strftime("%Y-%m"),
             "from_id": src.id, "to_id": dst.id, "from": st["name"], "to": status(db, dst, today)["name"],
             "amount": float(amt), "note": note[:80], "at": date.today().isoformat()}
    log_ = [m for m in log_ if m["month"] >= (add_months(month, -2)).strftime("%Y-%m")] + [entry]
    settings_store.put(db, "budget_moves", json.dumps(log_))
    db.commit()
    return entry


def undo_move(db: Session, move_id: int) -> dict:
    log_ = _moves(db)
    m = next((x for x in log_ if x["id"] == int(move_id)), None)
    if m is None:
        raise ValueError("That move isn't there any more")
    month = date.fromisoformat(m["month"] + "-01")
    mine = {b.id: b for b in visible(db)}
    for bid, d in ((m["from_id"], Decimal(str(m["amount"]))), (m["to_id"], -Decimal(str(m["amount"])))):
        b = mine.get(bid)
        row = _limit_row(db, b, month) if b else None
        if row is not None:
            row.moved = Decimal(row.moved or 0) + d
    settings_store.put(db, "budget_moves", json.dumps([x for x in log_ if x["id"] != m["id"]]))
    db.commit()
    return m


def moves_this_month(db: Session, today: date | None = None) -> list[dict]:
    month = (today or date.today()).strftime("%Y-%m")
    mine = {b.id for b in visible(db)}
    return [m for m in _moves(db) if m["month"] == month and m["from_id"] in mine]


def suggest_moves(db: Session, book: str, today: date | None = None) -> list[dict]:
    """Cover budgets that look set to go over with money from budgets that look set to finish under.
    Only takes from the part that stays under even in a pricey month; rounds up to $5."""
    rows = [status(db, b, today) for b in visible(db, book) if b.category_id is not None]
    def high(r):
        return max((r["likely"] or {}).get("high", r["projected"]), r["projected"], r["spent"])
    spare = sorted(([r, max(0.0, r["amount"] - high(r))] for r in rows), key=lambda x: -x[1])
    out = []
    for r in sorted(rows, key=lambda r: r["amount"] - max(r["projected"], r["spent"])):
        short = max(r["projected"], r["spent"]) - r["amount"]
        if short < 1:
            continue
        need = float(-(-int(short) // 5) * 5)
        for s in spare:
            if need <= 0 or s[1] < 5 or s[0]["id"] == r["id"]:
                continue
            take = min(need, float(int(s[1] // 5) * 5))
            if take <= 0:
                continue
            out.append({"from_id": s[0]["id"], "from": s[0]["name"], "to_id": r["id"], "to": r["name"], "amount": take})
            s[1] -= take
            need -= take
    return out
