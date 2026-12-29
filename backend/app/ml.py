"""Machine-learned forecasts, trained on your own history.

For every category, several forecasting methods compete on the last 6 months of history (each predicts those months
as if it didn't know them yet, 1 to 3 months ahead). The one that would have been closest wins for that category:

- rules:     the original explainable rules (usual amount / same month last year / 12-month average)
- average:   the last 6 months' average
- seasonal:  Holt-Winters exponential smoothing with a yearly pattern (needs 2+ years), else simple smoothing
- boosting:  one gradient-boosted model trained across all your categories at once (lags, same month last year,
             rolling averages, time of year), so it can learn patterns no single category has enough data for

Ranges come from how far off the winning method was in that test. On top of the monthly forecasts, it learns how each
category usually builds up during a month (rent on the 1st, a bill on the 20th, groceries steady) to predict where a
budget will land by month end.

Training takes seconds and runs on the server, in the background, whenever the data has changed (and at least daily
when you use the app). Nothing leaves the server.
"""
import json
import logging
import threading
import time
import warnings
from collections import defaultdict
from datetime import date, datetime, timedelta
from statistics import mean, median

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import settings_store
from .access import account_clause
from .models import Account, Transaction
from .stats import add_months, book_transactions, classify, month_for

log = logging.getLogger(__name__)
MAX_MONTHS = 48
TEST_MONTHS = 6
HORIZONS = (1, 2, 3)
AHEAD = 12
_lock = threading.Lock()
_training: set[str] = set()


def _mk(d: date) -> tuple[int, int]:
    return d.year, d.month


def _months(first: date, n: int) -> list[tuple[int, int]]:
    return [_mk(add_months(first, i)) for i in range(n)]


# ---------------------------------------------------------------- data
def load(db: Session, book: str, today: date):
    """Monthly totals per category (full months only), income, colors, and within-month curves."""
    this_month = today.replace(day=1)
    first = add_months(this_month, -MAX_MONTHS)
    cats: dict[str, dict[tuple, float]] = defaultdict(lambda: defaultdict(float))
    daily: dict[str, dict[tuple, dict[int, float]]] = defaultdict(lambda: defaultdict(lambda: defaultdict(float)))
    colors: dict[str, str] = {}
    income: dict[tuple, float] = defaultdict(float)
    for t in book_transactions(db, book, first, add_months(this_month, 1)):
        kind = classify(t, book)
        k = _mk(month_for(t, book))
        if kind == "expense":
            name = t.category.name if t.category else "Uncategorized"
            colors[name] = t.category.color if t.category else "#8E8E93"
            cats[name][k] += float(-t.amount)
            day = t.posted.day if _mk(t.posted) == k else 31  # paid after the month it's for
            daily[name][k][day] += float(-t.amount)
            daily["__all__"][k][day] += float(-t.amount)
        elif kind == "income":
            income[k] += float(t.amount)
    seen = sorted({m for v in cats.values() for m in v} | set(income))
    seen = [m for m in seen if m < _mk(this_month)]
    if not seen:
        return None
    start = date(seen[0][0], seen[0][1], 1)
    n = (this_month.year - start.year) * 12 + this_month.month - start.month
    return {"months": _months(start, n), "cats": cats, "colors": colors, "income": income, "daily": daily,
            "current": _mk(this_month)}


def _series(values: dict, months: list) -> np.ndarray:
    """Amounts per month from the category's first appearance (zeros where nothing was spent)."""
    first = next((i for i, m in enumerate(months) if values.get(m)), None)
    if first is None:
        return np.array([])
    return np.array([values.get(m, 0.0) for m in months[first:]], dtype=float)


# ---------------------------------------------------------------- candidate methods
def m_average(y: np.ndarray, h: int, **_) -> list[float]:
    return [float(np.mean(y[-6:]))] * h


def m_rules(y: np.ndarray, h: int, months: list, **_) -> list[float]:
    from .forecast import _forecast_series
    ms = months[-len(y):]
    values = {m: float(v) for m, v in zip(ms, y) if v}
    last = ms[-1]
    fut = [_mk(add_months(date(last[0], last[1], 1), i + 1)) for i in range(h)]
    method, out = _forecast_series(values, ms[-24:], fut)
    return [o[0] for o in out] if method else [0.0] * h


def m_seasonal(y: np.ndarray, h: int, **_) -> list[float]:
    from statsmodels.tsa.holtwinters import ExponentialSmoothing, SimpleExpSmoothing
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        if len(y) >= 26 and np.count_nonzero(y) >= 12:
            fit = ExponentialSmoothing(y, trend="add", damped_trend=True, seasonal="add", seasonal_periods=12,
                                       initialization_method="estimated").fit()
        else:
            fit = SimpleExpSmoothing(y, initialization_method="estimated").fit()
        return [max(0.0, float(v)) for v in fit.forecast(h)]


class Booster:
    """One gradient-boosted model across all categories."""
    FEATS = 13

    def __init__(self):
        self.model = None

    @staticmethod
    def feats(y: list[float], t: int, month: int, code: int) -> list[float]:
        def lag(k):
            return y[t - k] if t - k >= 0 else np.nan
        win = lambda k: y[max(0, t - k):t]  # noqa: E731
        w3, w6, w12 = win(3), win(6), win(12)
        return [lag(1), lag(2), lag(3), lag(12),
                float(np.mean(w3)) if w3 else np.nan, float(np.mean(w6)) if w6 else np.nan,
                float(np.mean(w12)) if w12 else np.nan, float(np.std(w6)) if len(w6) > 1 else np.nan,
                float(np.count_nonzero(w12)) if w12 else 0.0,
                np.sin(2 * np.pi * month / 12), np.cos(2 * np.pi * month / 12), float(month), float(code)]

    def fit(self, data: dict[str, tuple[np.ndarray, list]], codes: dict[str, int]) -> "Booster":
        from sklearn.ensemble import HistGradientBoostingRegressor
        X, Y = [], []
        for name, (y, ms) in data.items():
            yl = list(y)
            for t in range(3, len(yl)):
                X.append(self.feats(yl, t, ms[t][1], codes[name]))
                Y.append(yl[t])
        if len(Y) < 40:
            return self
        self.model = HistGradientBoostingRegressor(loss="absolute_error", max_iter=250, learning_rate=0.06, max_leaf_nodes=15,
                                                   min_samples_leaf=8, l2_regularization=1.0,
                                                   categorical_features=[self.FEATS - 1], random_state=0)
        self.model.fit(np.array(X, dtype=float), np.array(Y, dtype=float))
        return self

    def predict(self, y: np.ndarray, months: list, h: int, code: int) -> list[float] | None:
        if self.model is None:
            return None
        yl, out = list(y), []
        last = months[-1]
        for i in range(h):
            m = _mk(add_months(date(last[0], last[1], 1), i + 1))
            v = max(0.0, float(self.model.predict(np.array([self.feats(yl, len(yl), m[1], code)], dtype=float))[0]))
            out.append(v)
            yl.append(v)
        return out


def m_profile(y: np.ndarray, h: int, months: list, **_) -> list[float]:
    """Recent level x this category's yearly pattern, averaged over every year you have (shrunk when there's only
    a year or two to go on), so one unusual month last year doesn't set next year's forecast."""
    ms = months[-len(y):]
    level = float(np.mean(y[-12:]))
    by_year = defaultdict(dict)
    for (yr, mo), v in zip(ms, y):
        by_year[yr][mo] = v
    idx = defaultdict(list)
    for vals in by_year.values():
        if len(vals) >= 10:
            a = mean(vals.values())
            if a > 0:
                for mo, v in vals.items():
                    idx[mo].append(min(3.0, v / a) - 1)
    last = ms[-1]
    out = []
    for i in range(h):
        mo = add_months(date(last[0], last[1], 1), i + 1).month
        r = idx.get(mo, [])
        shrunk = (sum(r) / (len(r) + 1)) if r else 0.0
        out.append(max(0.0, level * (1 + shrunk)))
    return out


METHODS = {"rules": m_rules, "average": m_average, "seasonal": m_seasonal, "profile": m_profile}
LABEL = {"rules": "Usual pattern", "average": "Recent average", "seasonal": "Seasonal model", "profile": "Yearly pattern",
         "boosting": "Learned model"}


# ---------------------------------------------------------------- training
def train(db: Session, book: str, today: date | None = None) -> dict:
    t0 = time.time()
    today = today or date.today()
    d = load(db, book, today)
    if d is None:
        return {"ready": False, "reason": "No history yet."}
    months = d["months"]
    names = [n for n, v in d["cats"].items() if sum(v.get(m, 0.0) for m in months) > 0]
    codes = {n: i for i, n in enumerate(sorted(names))}
    full = {n: _series(d["cats"][n], months) for n in names}
    full = {n: y for n, y in full.items() if len(y)}
    n_test = min(TEST_MONTHS, max(0, len(months) - 12))

    # backtest: for each of the last n_test months as a starting point, predict 1-3 months ahead with data before it
    errors: dict[str, dict[str, list[float]]] = defaultdict(lambda: defaultdict(list))
    for k in range(n_test, 0, -1):
        cut = len(months) - k  # train on months[:cut]
        train_ms = months[:cut]
        hist = {n: (y[: len(y) - (len(months) - cut)], train_ms) for n, y in full.items()}
        hist = {n: v for n, v in hist.items() if len(v[0]) >= 3}
        booster = Booster().fit({n: (y, ms[-len(y):]) for n, (y, ms) in hist.items()}, codes)
        hmax = min(max(HORIZONS), k)
        for n, (y, ms) in hist.items():
            actual = full[n][len(y): len(y) + hmax]
            preds = {}
            for name, fn in METHODS.items():
                try:
                    preds[name] = fn(y, hmax, months=ms)
                except Exception:  # a method that can't handle this series just doesn't compete
                    pass
            b = booster.predict(y, ms, hmax, codes[n])
            if b is not None:
                preds["boosting"] = b
            for name, p in preds.items():
                errors[n][name].extend(abs(a - q) for a, q in zip(actual, p))

    # pick the winner per category, then forecast from all the history
    booster = Booster().fit({n: (y, months[-len(y):]) for n, y in full.items() if len(y) >= 3}, codes)
    cur = d["current"]
    fut = [_mk(add_months(date(cur[0], cur[1], 1), i)) for i in range(AHEAD + 1)]  # this month + 12 ahead
    out_cats = {}
    for n, y in full.items():
        errs = {m: float(np.mean(e)) for m, e in errors[n].items() if e}
        recent = np.mean(y[-12:]) if len(y) else 0
        if errs:
            # prefer simpler methods unless a fancier one is clearly better (5%+)
            order = ["rules", "average", "profile", "seasonal", "boosting"]
            best = min(errs, key=lambda m: (errs[m] * (1 + 0.05 * order.index(m)), order.index(m)))
        else:
            best = "rules"
        try:
            if best == "boosting":
                pts = booster.predict(y, months[-len(y):], len(fut), codes[n]) or m_rules(y, len(fut), months=months)
            else:
                pts = METHODS[best](y, len(fut), months=months)
        except Exception:
            best, pts = "average", m_average(y, len(fut))
        # further out, lean on the averaged yearly pattern: the winner was picked for 1-3 months ahead
        if best != "profile" and len(y) >= 12:
            prof = m_profile(y, len(fut), months=months)
            pts = [p if i <= 3 else (w := max(0.3, 1 - (i - 3) * 0.08)) * p + (1 - w) * q
                   for i, (p, q) in enumerate(zip(pts, prof))]
        abs_err = sorted(e for e in errors[n].get(best, []))
        q80 = float(np.quantile(abs_err, 0.8)) if abs_err else float(np.std(y[-12:])) if len(y) > 1 else 0.0
        out_cats[n] = {
            "method": best, "label": LABEL[best], "color": d["colors"].get(n, "#8E8E93"),
            "error": round(errs.get(best, q80), 2), "q80": round(q80, 2),
            "baseline_error": round(errs.get("average", errs.get(best, 0)), 2),
            "errors": {m: round(v, 2) for m, v in errs.items()},
            "avg_12": round(float(recent), 2),
            "forecast": [round(max(0.0, p), 2) for p in pts],
        }
    curves = {}
    for n, by_month in d["daily"].items():
        fracs = defaultdict(list)
        for m in months[-12:]:
            days = by_month.get(m)
            tot = sum(days.values()) if days else 0
            if tot <= 0:
                continue
            run = 0.0
            for day in range(1, 32):
                run += days.get(day, 0.0)
                fracs[day].append(run / tot)
        if fracs:
            curves[n] = [round(median(fracs[day]), 4) for day in range(1, 32)]

    inc_months = [d["income"].get(m) for m in months[-6:] if d["income"].get(m)]
    model = {"ready": True, "book": book, "trained": datetime.now().isoformat(timespec="minutes"),
             "seconds": round(time.time() - t0, 1), "months_of_history": len(months), "tested_months": n_test,
             "future": [f"{y}-{m:02d}" for y, m in fut], "categories": out_cats, "curves": curves,
             "income": round(median(inc_months[-3:]), 2) if len(inc_months) >= 2 else None,
             "history_by_month": {f"{y}-{m:02d}": round(sum(v.get((y, m), 0.0) for v in d["cats"].values()), 2) for y, m in months},
             "fingerprint": fingerprint(db, book)}
    return model


def fingerprint(db: Session, book: str) -> str:
    """Changes when transactions are added, removed or recategorized (or a new month starts)."""
    n, total, latest, cats = db.execute(select(
        func.count(Transaction.id), func.coalesce(func.sum(Transaction.amount), 0), func.max(Transaction.id),
        func.coalesce(func.sum(func.coalesce(Transaction.category_id, 0) * (Transaction.id % 97 + 1)), 0)).join(Account)
        .where(account_clause(Account, book), Transaction.duplicate_of.is_(None))).one()
    return f"{n}:{float(total):.2f}:{latest}:{cats}:{date.today():%Y-%m}"


def _key(book: str) -> str:
    return "ml_personal" if book == "personal" else "ml_house"


def get(db: Session, book: str, wait: bool = True) -> dict | None:
    """The trained model for this book. Retrains when the data changed; the first time it trains right away."""
    raw = settings_store.get(db, _key(book))
    model = json.loads(raw) if raw else None
    stale = model is None or model.get("fingerprint") != fingerprint(db, book) or \
        datetime.fromisoformat(model["trained"]) < datetime.now() - timedelta(days=1)
    if not stale:
        return model
    if model is None and wait:
        return retrain(db, book)
    _retrain_later(book)
    return model


def retrain(db: Session, book: str) -> dict:
    with _lock:
        model = train(db, book)
        settings_store.put(db, _key(book), json.dumps(model))
        db.commit()
    log.info("Trained %s forecasts in %ss", book, model.get("seconds"))
    return model


def _retrain_later(book: str) -> None:
    """Retrain in the background for the current person, so pages stay quick."""
    from . import access
    from . import db as dbmod
    owner, house = access.OWNER.get(), access.HOUSE.get()
    tag = f"{owner}:{book}"
    if tag in _training:
        return
    _training.add(tag)

    def run():
        try:
            access.OWNER.set(owner)
            access.HOUSE.set(house)
            with dbmod.SessionLocal() as s:
                retrain(s, book)
        except Exception:
            log.exception("Forecast training failed")
        finally:
            _training.discard(tag)
    threading.Thread(target=run, daemon=True).start()


# ---------------------------------------------------------------- uses
def month_end(model: dict | None, category: str | None, spent: float, today: date) -> dict | None:
    """Where a budget will likely land by month end: the forecast for this month, adjusted by how this month is going,
    using how that category usually builds up during a month. category=None is all spending."""
    if not model or not model.get("ready"):
        return None
    days = (add_months(today.replace(day=1), 1) - timedelta(days=1)).day
    day = min(today.day, 31)
    if category is None:
        cats = model["categories"].values()
        F = sum(c["forecast"][0] for c in cats)
        q = sum(c["q80"] ** 2 for c in cats) ** 0.5
        curve = model["curves"].get("__all__")
    else:
        c = model["categories"].get(category)
        if not c:
            return None
        F, q = c["forecast"][0], c["q80"]
        curve = model["curves"].get(category)
    f = curve[day - 1] if curve else day / days
    if day >= days:
        f = 1.0
    expected_by_now = F * f
    ratio = spent / expected_by_now if expected_by_now > 1 else 1.0
    ratio = min(2.5, max(0.4, ratio))
    remaining = F * (1 - f) * (1 + (ratio - 1) * f)  # running hot late in the month says more than early on
    proj = spent + max(0.0, remaining)
    spread = q * (1 - f)
    return {"projected": round(proj, 2), "low": round(max(spent, proj - spread), 2), "high": round(proj + spread, 2),
            "usual_by_now": round(expected_by_now, 2), "forecast": round(F, 2), "share_usually_spent": round(f * 100)}


def expensive_months(model: dict) -> dict:
    """The coming 12 months ranked by predicted spending, with what drives each one."""
    cats = model["categories"]
    future = model["future"][1:]
    rows = []
    for i, ym in enumerate(future, start=1):
        total = sum(c["forecast"][i] for c in cats.values())
        q = sum(c["q80"] ** 2 for c in cats.values()) ** 0.5
        drivers = sorted(((n, c["forecast"][i] - c["avg_12"]) for n, c in cats.items()), key=lambda x: -x[1])
        y, m = map(int, ym.split("-"))
        rows.append({"month": ym, "label": date(y, m, 1).strftime("%b %Y"), "spending": round(total, 2),
                     "low": round(max(0.0, total - q), 2), "high": round(total + q, 2),
                     "drivers": [{"category": n, "above_usual": round(v, 2)} for n, v in drivers[:3] if v >= 20]})
    avg = mean(r["spending"] for r in rows) if rows else 0
    for r in rows:
        r["vs_average"] = round(r["spending"] - avg, 2)
    ranked = sorted(rows, key=lambda r: -r["spending"])
    # what your history says about each calendar month (how far above/below that year's average)
    hist = model.get("history_by_month", {})
    by_year = defaultdict(dict)
    for ym, v in hist.items():
        y, m = map(int, ym.split("-"))
        by_year[y][m] = v
    idx = defaultdict(list)
    for ms in by_year.values():
        if len(ms) >= 10:
            a = mean(ms.values())
            for m, v in ms.items():
                if a:
                    idx[m].append(v / a - 1)
    seasonal = sorted(({"month": date(2000, m, 1).strftime("%B"), "pct": round(mean(v) * 100, 1), "years": len(v)}
                       for m, v in idx.items()), key=lambda x: -x["pct"])
    return {"months": rows, "top": [r["month"] for r in ranked[:3]], "average": round(avg, 2), "seasonal": seasonal}


def summary(model: dict) -> dict:
    """How the models did in testing, per category, for the Forecast page."""
    cats = model["categories"]
    tot_best = sum(c["error"] for c in cats.values())
    tot_base = sum(c["baseline_error"] for c in cats.values())
    counts = defaultdict(int)
    for c in cats.values():
        counts[c["label"]] += 1
    return {"trained": model["trained"], "seconds": model["seconds"], "months_of_history": model["months_of_history"],
            "tested_months": model["tested_months"], "methods": dict(counts),
            "improvement_pct": round((1 - tot_best / tot_base) * 100, 1) if tot_base else None,
            "typical_miss_total": round(sum(c["error"] ** 2 for c in cats.values()) ** 0.5, 2)}
