"""Shared-bill math for the House book."""
from collections import defaultdict
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy.orm import Session

from . import config
from .stats import add_months, classify, f

ZERO = Decimal("0")
CENT = Decimal("0.01")


def r2(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


_PEOPLE: dict = {}


def people() -> dict:
    """The two people splitting House bills (their display names), falling back to the configured names."""
    return {"a": _PEOPLE.get("a") or config.PERSON_A, "b": _PEOPLE.get("b") or config.PERSON_B}


def refresh_people(db: Session) -> None:
    from sqlalchemy import select

    from .models import User
    _PEOPLE.clear()
    for u in db.scalars(select(User).where(User.house_slot.in_(("a", "b")), User.house_access.is_(True))):
        _PEOPLE[u.house_slot] = u.name


def split_cost(cost: Decimal, split: str, a_pct: Decimal | None) -> tuple[Decimal, Decimal, Decimal]:
    """Returns (shared part, a-only part, b-only part)."""
    if split == "a":
        return ZERO, cost, ZERO
    if split == "b":
        return ZERO, ZERO, cost
    if split == "custom" and a_pct is not None:
        a = r2(cost * a_pct / 100)
        return ZERO, a, cost - a
    return cost, ZERO, ZERO


def _shares(shared: Decimal, a_only: Decimal, b_only: Decimal) -> tuple[Decimal, Decimal]:
    half = r2(shared / 2)
    return half + a_only, (shared - half) + b_only


def month_summary(db: Session, year: int, month: int) -> dict:
    start = date(year, month, 1)
    end = add_months(start, 1)
    from .billing_month import house_txs
    txs = house_txs(db, start, end)  # by the month each bill is for
    cats: dict[str, dict] = {}
    tot_shared = tot_a = tot_b = ZERO
    contrib = {"a": ZERO, "b": ZERO, "unassigned": ZERO}
    for tx in txs:
        kind = classify(tx, "house")
        if kind == "expense":
            cost = -tx.amount
            s, a, b = split_cost(cost, tx.split, tx.split_a_pct)
            tot_shared, tot_a, tot_b = tot_shared + s, tot_a + a, tot_b + b
            name = tx.category.name if tx.category else "Uncategorized"
            key = f"{name} · {people()[tx.split]}" if tx.split in ("a", "b") else name
            c = cats.setdefault(key, {"name": key, "category": name,
                                      "color": tx.category.color if tx.category else "#8E8E93",
                                      "amount": ZERO, "shared": ZERO, "a_only": ZERO, "b_only": ZERO,
                                      "splits": set()})
            c["amount"] += cost
            c["shared"] += s
            c["a_only"] += a
            c["b_only"] += b
            c["splits"].add(tx.split)
        elif kind == "contribution" and tx.amount > 0:
            contrib[tx.contributor if tx.contributor in ("a", "b") else "unassigned"] += tx.amount
    share_a, share_b = _shares(tot_shared, tot_a, tot_b)
    avgs = category_averages(db, year)
    bills = []
    for c in sorted(cats.values(), key=lambda c: c["amount"], reverse=True):
        a, b = _shares(c["shared"], c["a_only"], c["b_only"])
        splits = c.pop("splits")
        label = "50/50" if splits == {"shared"} else (
            f"{people()['a']} only" if splits == {"a"} else f"{people()['b']} only" if splits == {"b"} else "mixed")
        bills.append({"name": c["name"], "category": c["category"], "color": c["color"], "amount": f(c["amount"]),
                      "split": label, "a": f(a), "b": f(b), "year_avg": avgs.get(c["category"])})
    total = tot_shared + tot_a + tot_b
    prev = add_months(start, -1)
    prev_total = sum((-t.amount for t in house_txs(db, prev, start) if classify(t, "house") == "expense"), ZERO)
    return {
        "year": year, "month": month, "people": people(),
        "total": f(total), "previous_total": f(prev_total),
        "shared_total": f(tot_shared),
        "share": {"a": f(share_a), "b": f(share_b)},
        "contributed": {k: f(v) for k, v in contrib.items()},
        "owed": {"a": f(share_a - contrib["a"]), "b": f(share_b - contrib["b"])},
        "bills": bills,
    }


def category_averages(db: Session, year: int) -> dict[str, float]:
    table = year_table(db, year)
    return {row["category"]: row["average"] for row in table["rows"]}


def year_table(db: Session, year: int) -> dict:
    from .billing_month import house_txs, month_of
    txs = house_txs(db, date(year, 1, 1), date(year + 1, 1, 1))
    grid: dict[str, dict[int, Decimal]] = defaultdict(dict)
    colors = {}
    month_parts: dict[int, list[Decimal]] = defaultdict(lambda: [ZERO, ZERO, ZERO])
    for tx in txs:
        if classify(tx, "house") != "expense":
            continue
        name = tx.category.name if tx.category else "Uncategorized"
        colors[name] = tx.category.color if tx.category else "#8E8E93"
        cost = -tx.amount
        month = month_of(tx).month
        grid[name][month] = grid[name].get(month, ZERO) + cost
        s, a, b = split_cost(cost, tx.split, tx.split_a_pct)
        parts = month_parts[month]
        parts[0] += s
        parts[1] += a
        parts[2] += b
    rows = []
    for name, months in sorted(grid.items(), key=lambda kv: -sum(kv[1].values())):
        total = sum(months.values(), ZERO)
        # Months with no recorded bill are left out of the average; a real $0.00 counts.
        avg = total / len(months) if months else ZERO
        rows.append({"category": name, "color": colors[name],
                     "months": [f(months[m]) if m in months else None for m in range(1, 13)],
                     "total": f(total), "average": f(avg)})
    month_totals, a_tot, b_tot = [], ZERO, ZERO
    for m in range(1, 13):
        s, a_only, b_only = month_parts.get(m, [ZERO, ZERO, ZERO])
        a, b = _shares(s, a_only, b_only)
        a_tot, b_tot = a_tot + a, b_tot + b
        month_totals.append(f(s + a_only + b_only) if m in month_parts else None)
    return {"year": year, "people": people(), "rows": rows, "month_totals": month_totals,
            "person_totals": {"a": f(a_tot), "b": f(b_tot)},
            "total": f(sum((sum(r.values(), ZERO) for r in grid.values()), ZERO))}
