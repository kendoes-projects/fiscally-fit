"""Simple, explainable forecasts of the coming months, per category.

Methods (picked per category from its own history):
- fixed:    shows up most months with nearly the same amount (rent, internet, phone) -> its usual amount
- seasonal: has at least a year of history -> same month last year, scaled by how the last 3 months
            compare with the same 3 months a year earlier (electric, gas, water)
- average:  everything else -> average over the last 12 months, counting months with nothing as $0
- occasional: one-off costs (deposit, moving) -> $0 unless they came in the same month two years running
Ranges come from how much the category normally moves around.
"""
from collections import defaultdict
from datetime import date
from decimal import Decimal
from statistics import mean, median, pstdev

from sqlalchemy.orm import Session

from .house import _shares, people, split_cost
from .stats import add_months, book_transactions, classify, month_for

ZERO = Decimal("0")


def _month_key(d: date) -> tuple[int, int]:
    return d.year, d.month


def _history(db: Session, book: str, first: date, end: date):
    """Monthly totals per category plus income, and the share split for house bills."""
    cats: dict[str, dict[tuple, float]] = defaultdict(lambda: defaultdict(float))
    colors: dict[str, str] = {}
    income: dict[tuple, float] = defaultdict(float)
    person_part: dict[str, dict[str, float]] = defaultdict(lambda: {"shared": 0.0, "a": 0.0, "b": 0.0})
    for t in book_transactions(db, book, first, end):
        kind = classify(t, book)
        k = _month_key(month_for(t, book))
        if kind == "expense":
            name = t.category.name if t.category else "Uncategorized"
            colors[name] = t.category.color if t.category else "#8E8E93"
            cost = -t.amount
            cats[name][k] += float(cost)
            s, a, b = split_cost(cost, t.split, t.split_a_pct)
            person_part[name]["shared"] += float(s)
            person_part[name]["a"] += float(a)
            person_part[name]["b"] += float(b)
        elif kind == "income":
            income[k] += float(t.amount)
    return cats, colors, income, person_part


def _forecast_series(values: dict[tuple, float], months: list[tuple], future: list[tuple]):
    """values: month -> amount for past `months` (oldest first). Returns (method, [(f, lo, hi)] per future month)."""
    seen = [values.get(m) for m in months]
    present = [v for v in seen if v is not None]
    if not present:
        return None, []
    last12 = [values.get(m, 0.0) for m in months[-12:]]
    last12_present = [values[m] for m in months[-12:] if m in values]
    last6_present = [values[m] for m in months[-6:] if m in values]

    # occasional: one-off costs (deposit, moving). Only expected again if they came in the same month two years running.
    if len(last12_present) <= 2:
        out = []
        for fm in future:
            y1, y2 = values.get((fm[0] - 1, fm[1])), values.get((fm[0] - 2, fm[1]))
            base = (y1 + y2) / 2 if (y1 is not None and y2 is not None) else 0.0
            out.append((base, 0.0, base))
        return "occasional", out

    span = [m for m, v in zip(months, seen) if v is not None]
    has_year = bool(span) and (span[-1][0] * 12 + span[-1][1]) - (span[0][0] * 12 + span[0][1]) >= 12 and len(present) >= 8
    ratio = 1.0
    if has_year:
        # How this year compares with last year, using the last 3 months that have a bill in both years.
        recent = [values[m] for m in months[-3:] if m in values]
        year_ago = [values[m] for m in months[-15:-12] if m in values]
        ratio = (mean(recent) / mean(year_ago)) if recent and year_ago and mean(year_ago) > 0 else 1.0
        ratio = min(2.0, max(0.5, ratio))
    typical = median(present)

    def seasonal():
        sd = pstdev(present) if len(present) > 1 else 0.0
        out = []
        for fm in future:
            ly = values.get((fm[0] - 1, fm[1]))
            if ly is None or ly < 0.15 * typical or ly > 6 * typical:  # missing or a one-off month (move-in, $0 rent)
                base = (median(last6_present) if last6_present else typical)
            else:
                base = ly * ratio
            out.append((base, max(0.0, base - sd * 0.6), base + sd * 0.6))
        return "seasonal", out

    # fixed: in at least 4 of the last 6 months and steady — unless last year's same months say otherwise (heating)
    if len(last6_present) >= 4:
        avg = mean(last6_present)
        spread = pstdev(last6_present) / avg if avg else 1
        if spread <= 0.1:
            base = median(last6_present[-3:])
            if has_year and base:
                # Steady lately, but did the coming months look different last year (e.g. winter heating)?
                checks = [values.get((fm[0] - 1, fm[1])) for fm in future[:3]]
                checks = [ly for ly in checks if ly is not None]
                off = [ly for ly in checks if abs(ly * ratio - base) / base > 0.25]
                if checks and len(off) * 2 >= len(checks) + 1:
                    return seasonal()
            sd = pstdev(last6_present)
            return "fixed", [(base, max(0.0, base - sd), base + sd) for _ in future]
    if has_year:
        return seasonal()
    base = mean(last12)
    sd = pstdev(last12) if len(last12) > 1 else 0.0
    return "average", [(base, max(0.0, base - sd), base + sd) for _ in future]


def forecast(db: Session, book: str, horizon: int = 6, today: date | None = None, model: dict | None = None) -> dict:
    today = today or date.today()
    this_month = today.replace(day=1)
    # Forecasts are built from the 24 full months before this one and start next month;
    # the current month is shown as "so far".
    first = add_months(this_month, -24)
    months = [_month_key(add_months(first, i)) for i in range(24)]
    future_dates = [add_months(this_month, i + 1) for i in range(horizon)]
    future = [_month_key(d) for d in future_dates]
    cats, colors, income, person_part = _history(db, book, first, add_months(this_month, 1))
    history_months = sum(1 for m in months if any(m in v for v in cats.values()) or m in income)

    totals = [[0.0, 0.0, 0.0] for _ in future]
    var = [0.0 for _ in future]
    per_person = [[ZERO, ZERO, ZERO] for _ in future]  # shared, a-only, b-only
    categories = []
    learned = (model or {}).get("categories", {}) if (model or {}).get("ready") else {}
    for name, values in cats.items():
        m = learned.get(name)
        if m and len(m["forecast"]) > horizon:
            q = m["q80"]
            method, series = m["label"], [(f, max(0.0, f - q), f + q) for f in m["forecast"][1:horizon + 1]]
        else:
            method, series = _forecast_series(values, months, future)
        if not method:
            continue
        parts = person_part[name]
        whole = parts["shared"] + parts["a"] + parts["b"] or 1.0
        for i, (fc, lo, hi) in enumerate(series):
            totals[i][0] += fc
            var[i] += ((hi - lo) / 2) ** 2  # treat categories as independent
            per_person[i][0] += Decimal(str(round(fc * parts["shared"] / whole, 2)))
            per_person[i][1] += Decimal(str(round(fc * parts["a"] / whole, 2)))
            per_person[i][2] += Decimal(str(round(fc * parts["b"] / whole, 2)))
        last12 = [values.get(m, 0.0) for m in months[-12:]]
        categories.append({"name": name, "color": colors.get(name, "#8E8E93"), "method": method,
                           "typical_miss": m["error"] if m else None, "average_miss": m["baseline_error"] if m else None,
                           "next": round(series[0][0], 2), "low": round(series[0][1], 2), "high": round(series[0][2], 2),
                           "last_12_avg": round(mean(last12), 2),
                           "last_year_same_month": round(values[(future[0][0] - 1, future[0][1])], 2)
                           if (future[0][0] - 1, future[0][1]) in values else None})
    categories.sort(key=lambda c: -c["next"])

    inc_values = [income.get(m) for m in months[-6:] if income.get(m)]
    inc = median(inc_values[-3:]) if len(inc_values) >= 2 else None
    out_months, cumulative = [], 0.0
    for i, d in enumerate(future_dates):
        spend = totals[i][0]
        sd = var[i] ** 0.5
        row = {"month": d.strftime("%Y-%m"), "label": d.strftime("%b %Y"), "spending": round(spend, 2),
               "low": round(max(0.0, spend - sd), 2), "high": round(spend + sd, 2)}
        if book == "personal" and inc is not None:
            row["income"] = round(inc, 2)
            row["savings"] = round(inc - spend, 2)
            cumulative += inc - spend
            row["cumulative_savings"] = round(cumulative, 2)
        if book == "house":
            a, b = _shares(*per_person[i])
            row["share_a"], row["share_b"] = float(a), float(b)
        out_months.append(row)

    history = []
    for m in months[-11:] + [_month_key(this_month)]:
        d = date(m[0], m[1], 1)
        history.append({"month": d.strftime("%Y-%m"), "label": d.strftime("%b %Y") + (" (so far)" if d == this_month else ""),
                        "spending": round(sum(v.get(m, 0.0) for v in cats.values()), 2),
                        "income": round(income.get(m, 0.0), 2)})
    notes = []
    if history_months < 3:
        notes.append("There are fewer than 3 months of history in this book, so these numbers are rough. "
                     "They get better as the bank sync builds up history.")
    if book == "personal" and inc is None:
        notes.append("No regular income yet, so projected savings can't be worked out. "
                     "Categorize your paychecks as income to turn this on.")
    return {"book": book, "people": people(), "history_months": history_months, "income_per_month": inc,
            "months": out_months, "history": history, "categories": categories, "notes": notes}
