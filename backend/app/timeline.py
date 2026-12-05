"""Your money timeline: the milestones behind you and the ones coming up, from what Fiscally Fit already knows.

Behind you: when you started tracking each account, big purchases and assets, raises (income that stepped up and
stayed), debts paid off, net-worth milestones, budget-plan stages. Ahead: debts paid off at today's pace, set-aside
due dates, warranties ending, plan stages, goals' target dates, retirement."""
import statistics
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .access import account_clause, owner
from .models import Account, BalanceSnapshot, Goal, Transaction
from .stats import account_value, book_transactions, classify


def _ev(d: date, kind: str, title: str, detail: str = "", amount: float | None = None, link: str | None = None, future=None) -> dict:
    return {"date": d.isoformat(), "kind": kind, "title": title, "detail": detail, "amount": round(amount, 2) if amount is not None else None,
            "link": link, "future": d > date.today() if future is None else future}


def build(db: Session, today: date | None = None) -> dict:
    today = today or date.today()
    ev: list[dict] = []
    accts = list(db.scalars(select(Account).where(account_clause(Account, "personal"), Account.hidden.is_(False))))
    # started tracking
    for a in accts:
        first = db.scalar(select(func.min(Transaction.posted)).where(Transaction.account_id == a.id))
        if first:
            ev.append(_ev(first, "start", f"Started tracking {a.label}", a.type, link="/accounts"))
    txs = book_transactions(db, "personal", today - timedelta(days=365 * 6), today + timedelta(days=1))
    # big one-off purchases (top 12, $500+)
    big = sorted((t for t in txs if t.amount <= -500 and classify(t, "personal") == "expense"
                  and not (t.category and t.category.name.lower() in ("rent", "housing (to house)", "loan payments", "car payment", "taxes"))),
                 key=lambda t: t.amount)[:12]
    for t in big:
        ev.append(_ev(t.posted, "purchase", f"{t.payee or t.description}", t.category.name if t.category else "", float(-t.amount),
                      f"/transactions?q={(t.payee or '')[:30]}"))
    # income steps: 3-month average up 10%+ vs the 3 before, and it held
    inc = defaultdict(float)
    for t in txs:
        if classify(t, "personal") == "income":
            inc[t.posted.replace(day=1)] += float(t.amount)
    months = sorted(inc)
    for i in range(3, len(months) - 2):
        before = statistics.mean(inc[m] for m in months[i - 3:i])
        after = statistics.mean(inc[m] for m in months[i:i + 3])
        if before > 500 and after >= before * 1.10 and not any(e["kind"] == "raise" and abs((date.fromisoformat(e["date"]) - months[i]).days) < 120 for e in ev):
            ev.append(_ev(months[i], "raise", "Income stepped up", f"about ${before:,.0f} → ${after:,.0f} a month", after - before))
    # debts paid off + net-worth milestones from balance snapshots
    snaps = defaultdict(list)
    for s in db.scalars(select(BalanceSnapshot).where(BalanceSnapshot.account_id.in_([a.id for a in accts])).order_by(BalanceSnapshot.date)):
        snaps[s.account_id].append(s)
    by_id = {a.id: a for a in accts}
    for aid, rows in snaps.items():
        a = by_id[aid]
        if a.type in ("credit", "loan"):
            for prev, cur in zip(rows, rows[1:]):
                if abs(float(prev.balance)) >= 100 and abs(float(cur.balance)) < 1 and a.type == "loan":
                    ev.append(_ev(cur.date, "payoff", f"Paid off {a.label}", "", abs(float(prev.balance)), "/debt"))
    days = sorted({s.date for rows in snaps.values() for s in rows})
    if days:
        step, hit = 10000, set()
        last: dict[int, float] = {}
        idx = {aid: 0 for aid in snaps}
        for d in days[:: max(1, len(days) // 400)]:
            for aid, rows in snaps.items():
                while idx[aid] < len(rows) and rows[idx[aid]].date <= d:
                    last[aid] = float(account_value(by_id[aid].type, rows[idx[aid]].balance))
                    idx[aid] += 1
            nw = sum(last.values())
            mark = int(nw // step) * step
            if mark >= step and mark not in hit and len(last) >= max(1, len(snaps) // 2):
                hit |= {m for m in range(step, mark + 1, step)}
                ev.append(_ev(d, "networth", f"Net worth passed ${mark:,.0f}", "", float(mark), "/accounts"))
    # assets
    from .assets import mine, to_json
    for a in mine(db):
        j = to_json(db, a, today)
        if a.purchased_on:
            ev.append(_ev(a.purchased_on, "asset", f"Bought {a.name}", a.kind, j["price"], "/assets"))
        if a.sold_on:
            ev.append(_ev(a.sold_on, "asset", f"Sold {a.name}", "", j["sold_for"], "/assets"))
        if a.warranty_until and not a.sold_on:
            ev.append(_ev(a.warranty_until, "warranty", f"{a.name} warranty ends", "", None, "/assets"))
    # budget plan stages
    try:
        from .budget_plans import get_plan
        for st in (get_plan(db).get("stages") or []):
            if st.get("starts"):
                ev.append(_ev(date.fromisoformat(st["starts"][:7] + "-01"), "plan", f"Budget plan: {st.get('name', 'new stage')}", "", None, "/budgets"))
    except Exception:  # noqa: BLE001
        pass
    # debts paid off at today's pace
    try:
        from .debt_growth import build as dg
        for d in dg(db, 6, today)["debts"]:
            o = d.get("outlook") or {}
            if o.get("date") and d["balance"] > 1:
                ev.append(_ev(date.fromisoformat(o["date"] + "-01"), "payoff", f"{d['name']} paid off (at today's pace)",
                              f"{o['months']} months, ${o.get('interest') or 0:,.0f} interest to go", d["balance"], "/debt/growth"))
    except Exception:  # noqa: BLE001
        pass
    # set-asides due
    try:
        from .set_asides import listing
        months = {m: i for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}
        for s in listing(db, "personal", today)["items"]:
            parts = (s.get("due") or "").split()
            if len(parts) == 2 and parts[0][:3] in months and parts[1].isdigit():
                ev.append(_ev(date(int(parts[1]), months[parts[0][:3]], 1), "setaside", f"{s['name']} due", "", s.get("yearly"), "/set-asides"))
    except Exception:  # noqa: BLE001
        pass
    # goals
    for g in db.scalars(select(Goal).where(Goal.owner_id == owner())):
        if g.target_date:
            ev.append(_ev(g.target_date, "goal", f"Goal: {g.name}", f"target ${float(g.target):,.0f}", float(g.target), "/goals"))
    # retirement
    try:
        from .wealth import prefs
        p = prefs(db)
        if p.get("birth_year"):
            ev.append(_ev(date(int(p["birth_year"]) + int(p["retire_age"]), 1, 1), "retire", f"Retirement at {p['retire_age']}", "", None, "/wealth"))
    except Exception:  # noqa: BLE001
        pass
    ev.sort(key=lambda e: e["date"])
    return {"today": today.isoformat(), "events": ev,
            "counts": {"past": sum(1 for e in ev if not e["future"]), "future": sum(1 for e in ev if e["future"])}}
