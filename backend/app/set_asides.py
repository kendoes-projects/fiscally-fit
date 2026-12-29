"""Yearly costs set aside monthly ("sinking funds").

Each one has a yearly amount and, optionally, the month it's usually spent (gifts in December, car registration in
March). Fiscally Fit works out how much to put aside each month to have it ready in time, and tracks it:

  set aside so far = what you started with + the monthly amount for each month since you started
                     - what you've spent in its category since then
or, if it lives in its own savings account (Vacation Money, Car Savings...), that account's real balance.
"""
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .access import account_clause, category_clause, owner
from .models import Account, Category, SetAside, Transaction
from .stats import add_months

MONTH = ["", "January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
         "November", "December"]
# Edward Jones plan lines that are really once-or-twice-a-year costs, and the month they usually land
PLAN_LUMPY = {"Gifts": 12, "Travel": None, "Charitable Giving": 12, "Auto Insurance": None, "Clothing/Shoes": None,
              "Homeowners/Renters Insurance": None, "Education": None, "Medical": None}


def _months_between(a: date, b: date) -> int:
    return (b.year - a.year) * 12 + b.month - a.month


def _spent(db: Session, s: SetAside, since: date, until: date | None = None) -> Decimal:
    if not s.category_id:
        return Decimal(0)
    q = select(func.coalesce(func.sum(Transaction.amount), 0)).join(Account).where(
        account_clause(Account, s.book), Transaction.category_id == s.category_id, Transaction.duplicate_of.is_(None),
        Transaction.has_parts.isnot(True),  # a split charge counts through its parts
        Transaction.posted >= since)
    if until:
        q = q.where(Transaction.posted < until)
    return Decimal(-(db.scalar(q) or 0))


def status(db: Session, s: SetAside, today: date) -> dict:
    yearly = Decimal(s.yearly)
    plain = (yearly / 12).quantize(Decimal("0.01"))
    month0 = s.started.replace(day=1)
    months_in = _months_between(month0, today.replace(day=1)) + 1  # this month's share counts as set aside
    spent_since = _spent(db, s, s.started)
    acct = db.get(Account, s.account_id) if s.account_id else None
    if acct is not None:
        saved = Decimal(acct.balance or 0)
        how = f"balance of {acct.label}"
    else:
        saved = Decimal(s.saved_at_start or 0) + plain * months_in - spent_since
        how = "set aside on paper"
    year_start = today.replace(month=1, day=1)
    spent_year = _spent(db, s, year_start)
    # next time it's due, and what's needed by then
    if s.due_month:
        due = today.replace(day=1, month=s.due_month)
        if due < today.replace(day=1) or (due.month == today.month and spent_year >= yearly * Decimal("0.8")):
            due = add_months(due, 12)  # this year's is done: save for next year's
        if s.first_due and s.first_due > due:
            due = s.first_due.replace(day=1)
        # contributions still to come before it's spent (on paper, this month's is already counted)
        future = _months_between(today.replace(day=1), due) + (1 if acct is not None else 0)
        need = yearly - saved
        monthly = plain if need <= 0 else max(plain if acct is None else Decimal(0), (need / max(1, future)).quantize(Decimal("0.01")))
        on_track = saved + plain * future >= yearly * Decimal("0.98")
        months_left, due_txt = future, f"{MONTH[due.month]} {due.year}"
    else:
        monthly, months_left, due_txt = plain, None, "spread through the year"
        on_track = saved >= 0
    return {"id": s.id, "name": s.name, "yearly": float(yearly), "due_month": s.due_month, "due": due_txt,
            "months_left": months_left, "monthly": float(monthly), "plain_monthly": float(plain),
            "saved": float(round(saved, 2)), "how": how, "spent_this_year": float(round(spent_year, 2)),
            "spent_since_start": float(round(spent_since, 2)), "started": s.started.isoformat(),
            "category_id": s.category_id, "category": s.category_id and (db.get(Category, s.category_id) or Category()).name,
            "account_id": s.account_id, "account": acct.label if acct else None, "on_track": bool(on_track),
            "too_close": bool(s.due_month and months_left is not None and months_left <= 2 and not on_track and spent_year < yearly / 2),
            "pct": float(min(100, max(0, saved / yearly * 100))) if yearly else 0.0}


def listing(db: Session, book: str = "personal", today: date | None = None) -> dict:
    today = today or date.today()
    items = list(db.scalars(select(SetAside).where(SetAside.book == book, SetAside.owner_id == owner()).order_by(SetAside.name)))
    rows = [status(db, s, today) for s in items]
    # a 12-month look ahead: which months the money gets spent
    ahead = []
    for i in range(12):
        m = add_months(today.replace(day=1), i)
        due = [r for r in rows if r["due_month"] == m.month]
        ahead.append({"month": m.strftime("%b %Y"), "items": [{"name": r["name"], "amount": r["yearly"]} for r in due],
                      "total": round(sum(r["yearly"] for r in due), 2)})
    cats = [{"id": c.id, "name": c.name} for c in db.scalars(select(Category).where(
        category_clause(Category, book), Category.kind == "expense").order_by(Category.name))]
    accts = [{"id": a.id, "name": a.label, "balance": float(a.balance or 0)} for a in db.scalars(select(Account).where(
        account_clause(Account, book), Account.hidden.is_(False), Account.type.in_(("savings", "checking"))).order_by(Account.name))]
    return {"items": rows, "monthly_total": round(sum(r["monthly"] for r in rows), 2),
            "yearly_total": round(sum(r["yearly"] for r in rows), 2), "ahead": ahead,
            "suggestions": suggestions(db, book, items, today), "categories": cats, "accounts": accts}


def suggestions(db: Session, book: str, existing: list[SetAside], today: date) -> list[dict]:
    """Ideas: lumpy lines from the Edward Jones plan, yearly and quarterly bills, and months that spike every year."""
    have = {s.name.lower() for s in existing} | {s.category_id for s in existing if s.category_id}
    cats = {c.name.lower(): c for c in db.scalars(select(Category).where(category_clause(Category, book)))}
    out: list[dict] = []

    def add(name, yearly, due, cat, why):
        if name.lower() in have or (cat and cat.id in have) or yearly < 50 or any(o["name"].lower() == name.lower() for o in out):
            return
        out.append({"name": name, "yearly": round(float(yearly), 2), "due_month": due, "category_id": cat.id if cat else None,
                    "category": cat.name if cat else None, "why": why})

    if book == "personal":
        from .budget_plans import current_stage, get_plan
        st = current_stage(get_plan(db), today)
        for ln in (st or {}).get("lines", []):
            label = ln.get("label") or ln.get("name") or ""
            if label in PLAN_LUMPY and ln.get("amount", 0) > 0:
                cid = int(ln["map"][4:]) if str(ln.get("map", "")).startswith("cat:") else None
                cat = db.get(Category, cid) if cid else cats.get(label.lower())
                nice = {"Homeowners/Renters Insurance": "Renters insurance", "Clothing/Shoes": "Clothing",
                        "Charitable Giving": "Giving"}.get(label, label)
                add(nice, ln["amount"] * 12, PLAN_LUMPY[label], cat,
                    f"From your Edward Jones plan: ${ln['amount']:,.0f}/month, ${ln['amount'] * 12:,.0f}/year")
    from .recurring import detect
    for r in detect(db, book, today):
        if r["ended"] or r["frequency"] not in ("yearly", "quarterly"):
            continue
        due = date.fromisoformat(r["next_due"]).month if r["frequency"] == "yearly" else None
        add(r["name"][:60], r["yearly_cost"], due, db.get(Category, r["category_id"]) if r.get("category_id") else None,
            f"A {r['frequency']} bill: about ${r['amount']:,.0f} each time, next due {date.fromisoformat(r['next_due']):%b %Y}")
    try:  # categories that spike in the same month every year (from the forecast models)
        from . import ml
        model = ml.get(db, book, wait=False)
        if model and model.get("ready"):
            for name, c in model["categories"].items():
                f = c["forecast"][1:13]
                if len(f) < 12 or not c["avg_12"]:
                    continue
                peak = max(range(12), key=lambda i: f[i])
                if f[peak] > max(150, c["avg_12"] * 2.2) and name.lower() in cats:
                    month = add_months(today.replace(day=1), peak + 1).month
                    add(name, sum(f), month, cats[name.lower()],
                        f"Your forecast expects {name} to jump to about ${f[peak]:,.0f} in {MONTH[month]}")
    except Exception:
        pass
    return out[:12]


def save(db: Session, body: dict, book: str = "personal", sid: int | None = None) -> SetAside:
    s = db.get(SetAside, sid) if sid else None
    if sid and (s is None or s.owner_id != owner()):
        raise ValueError("Not found")
    if s is None:
        s = SetAside(book=book, owner_id=owner(), started=date.today(), saved_at_start=Decimal(0))
        db.add(s)
    if "name" in body:
        s.name = str(body["name"]).strip()[:120] or "Set-aside"
    if "yearly" in body:
        s.yearly = Decimal(str(max(0.0, float(body["yearly"] or 0))))
    if "due_month" in body:
        v = body["due_month"]
        s.due_month = int(v) if v not in (None, "", 0) and 1 <= int(v) <= 12 else None
    if "category_id" in body:
        s.category_id = int(body["category_id"]) if body["category_id"] else None
    if "account_id" in body:
        s.account_id = int(body["account_id"]) if body["account_id"] else None
    if body.get("next_cycle"):  # too close to save for: aim at the following one
        st = status(db, s, date.today()) if s.id else None
        if st and s.due_month:
            yr = int(st["due"].split()[-1]) + 1
            s.first_due = date(yr, s.due_month, 1)
    if "saved_at_start" in body:
        s.saved_at_start = Decimal(str(float(body["saved_at_start"] or 0)))
        s.started = date.today()
    if not s.name:
        s.name = "Set-aside"
    if s.yearly is None:
        s.yearly = Decimal(0)
    db.commit()
    return s


def delete(db: Session, sid: int) -> None:
    s = db.get(SetAside, sid)
    if s is None or s.owner_id != owner():
        raise ValueError("Not found")
    db.delete(s)
    db.commit()
