"""Phone notifications through ntfy, plus the in-app inbox.

Every notification has a unique key, so the same thing is never sent twice.
`tick()` runs every 15 minutes: the daily digest, the monthly settle-up and the overnight receipt reading.
"""
import logging
import re
from datetime import date, datetime, timedelta
from decimal import Decimal

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import settings_store
from .access import acting_as, has_house, owner
from .models import Chore, Item, Notification, Transaction, User, VaultEntry

log = logging.getLogger("finance")

DEFAULTS = {
    "ntfy_url": "https://ntfy.sh", "ntfy_topic": "", "ntfy_token": "", "app_url": "",
    "notify_enabled": "false", "digest_hour": "8", "large_charge": "250", "receipt_hour": "3",
    "receipt_min": "10",
    "receipt_categories": "Groceries,Shopping,Food,House supplies,Pet food,Pet supplies,Cat food,Cat supplies,Personal care,Health,Gifts",
    "notify_large": "true", "notify_receipts": "true", "notify_digest": "true", "notify_settle": "true",
    "notify_sync": "true", "notify_budget": "true", "notify_wrap": "true", "wrap_day": "6", "wrap_hour": "18",
    "notify_anomaly": "false", "notify_lowbal": "true",
}
BOOL_KEYS = {"notify_enabled", "notify_large", "notify_receipts", "notify_digest", "notify_settle", "notify_sync",
             "notify_budget", "notify_wrap", "notify_anomaly"}


def get_settings(db: Session) -> dict:
    out = {}
    for k, default in DEFAULTS.items():
        v = settings_store.get(db, k, default)
        out[k] = (v == "true") if k in BOOL_KEYS else v
    out["ntfy_token_set"] = bool(out.pop("ntfy_token"))
    for k in ("digest_hour", "receipt_hour", "wrap_day", "wrap_hour"):
        out[k] = int(out[k])
    for k in ("large_charge", "receipt_min"):
        out[k] = float(out[k])
    return out


def save_settings(db: Session, data: dict) -> dict:
    for k, v in data.items():  # all values are checked before anything is stored
        if k not in DEFAULTS or v is None:
            continue
        if k in BOOL_KEYS:
            v = "true" if v else "false"
        ranges = {"wrap_day": (0, 6), "wrap_hour": (0, 23), "digest_hour": (0, 23), "receipt_hour": (0, 23)}
        if k in ranges:
            try:
                v = int(v)
            except (TypeError, ValueError):
                raise ValueError(f"{k.replace('_', ' ').capitalize()} should be a whole number") from None
            lo, hi = ranges[k]
            if not lo <= v <= hi:
                raise ValueError(f"{k.replace('_', ' ').capitalize()} should be between {lo} and {hi}")
        if k in ("large_charge", "receipt_min"):
            try:
                v = max(0.0, float(v))
            except (TypeError, ValueError):
                raise ValueError(f"{k.replace('_', ' ').capitalize()} should be a number") from None
        if k == "ntfy_topic":  # ntfy only takes letters, numbers, - and _ (a pasted "topic." is rejected)
            v = re.sub(r"[^A-Za-z0-9_-]", "", str(v).strip().rstrip(".,;:!?"))[:64]
        settings_store.put(db, k, str(v).strip())
    db.commit()
    return get_settings(db)


def _raw(db: Session, key: str) -> str:
    return settings_store.get(db, key, DEFAULTS.get(key, "")) or ""


LAST_ERROR = {"msg": ""}


def push(db: Session, title: str, body: str, link: str | None = None, tags: str = "", priority: int = 3,
         client: httpx.Client | None = None) -> bool:
    LAST_ERROR["msg"] = ""
    if _raw(db, "notify_enabled") != "true":
        LAST_ERROR["msg"] = "Notifications are turned off. Click Turn on first."
        return False
    if not _raw(db, "ntfy_topic").strip():
        LAST_ERROR["msg"] = "There's no topic. Type the same topic you subscribed to in the ntfy app."
        return False
    payload = {"topic": _raw(db, "ntfy_topic").strip().lstrip("/"), "title": title, "message": body or title, "priority": priority}
    if tags:
        payload["tags"] = [t.strip() for t in tags.split(",") if t.strip()]
    if link and _raw(db, "app_url").strip():
        payload["click"] = _raw(db, "app_url").rstrip("/") + link
    headers = {}
    if _raw(db, "ntfy_token"):
        headers["Authorization"] = f"Bearer {_raw(db, 'ntfy_token')}"
    client = client or httpx.Client(timeout=15)
    try:
        resp = client.post(_raw(db, "ntfy_url").rstrip("/"), json=payload, headers=headers)
        resp.raise_for_status()
        return True
    except httpx.HTTPStatusError as exc:
        detail = exc.response.text[:200].strip()
        LAST_ERROR["msg"] = f"ntfy answered {exc.response.status_code}: {detail or exc.response.reason_phrase}"
        log.warning("ntfy push failed: %s", LAST_ERROR["msg"])
        return False
    except httpx.HTTPError as exc:
        LAST_ERROR["msg"] = (f"Couldn't reach {_raw(db, 'ntfy_url')} from the server ({type(exc).__name__}: {exc}). "
                             "Check the server address, and that the Fiscally Fit container can reach the internet.")
        log.warning("ntfy push failed: %s", exc)
        return False


def notify(db: Session, key: str, title: str, body: str = "", link: str | None = None, kind: str = "info",
           tags: str = "", priority: int = 3, send: bool = True, client=None) -> bool:
    """Record in the current person's inbox and push to their phone, once per key."""
    uid = owner()
    if uid is None:
        return False
    key = f"u{uid}:{key}"
    if db.scalar(select(Notification).where(Notification.key == key)):
        return False
    n = Notification(key=key, title=title, body=body, link=link, kind=kind, owner_id=uid)
    db.add(n)
    db.commit()
    if send:
        n.pushed = push(db, title, body, link, tags, priority, client)
        db.commit()
    return True


def test_push(db: Session, client=None) -> bool:
    return push(db, "Fiscally Fit test", "Notifications from your finance app are working.", "/", "white_check_mark",
                client=client)


# ---------- events ----------

def after_sync(db: Session, new_ids: list[int], ok: bool = True, error: str | None = None, client=None) -> None:
    today = date.today()
    if not ok:
        if _raw(db, "notify_sync") == "true":
            notify(db, f"syncfail:{today}", "Bank sync failed", error or "Open Settings to see why.", "/settings",
                   "sync", "warning", 4, client=client)
        return
    if not new_ids:
        return
    txs = list(db.scalars(select(Transaction).where(Transaction.id.in_(new_ids))))
    me = db.get(User, owner()) if owner() else None
    house_people = [u for u in db.scalars(select(User).where(User.house_access.is_(True), User.active.is_not(False)))]
    for t in txs:
        if t.pending or t.duplicate_of or t.amount >= 0 or not t.account or not t.account.book:
            continue
        # A House purchase concerns everyone on the House side; a personal one only its owner.
        people = house_people if t.account.book == "house" else ([me] if me else [])
        for person in people:
            with acting_as(person):
                _purchase_alerts(db, t, client)
    from .budgets import check_alerts
    for person in {p.id: p for p in ([me] if me else []) + house_people}.values():
        with acting_as(person):
            check_alerts(db, client=client)


def _purchase_alerts(db: Session, t: Transaction, client=None) -> None:
    threshold = Decimal(_raw(db, "large_charge") or "0")
    min_receipt = Decimal(_raw(db, "receipt_min") or "0")
    cats = {c.strip().lower() for c in _raw(db, "receipt_categories").split(",") if c.strip()}
    cost = -t.amount
    name = t.payee or t.description
    if _raw(db, "notify_large") == "true" and threshold and cost >= threshold:
        notify(db, f"large:{t.id}", f"Large charge: ${cost:,.2f}", f"{name} on {t.account.label} ({t.posted:%b %d})",
               "/transactions", "large", "moneybag", 4, client=client)
    if t.category and t.category.name.lower() in cats and cost >= min_receipt and t.receipt_wanted is not False:
        if t.receipt_wanted is None:
            t.receipt_wanted = True
            db.commit()
        if _raw(db, "notify_receipts") == "true":
            notify(db, f"receipt:{t.id}", f"Got a receipt for {name}?",
                   f"${cost:,.2f} on {t.posted:%b %d}. Tap to snap a photo of it.", f"/receipts?tx={t.id}",
                   "receipt", "receipt", 3, client=client)


def digest_text(db: Session, today: date | None = None) -> tuple[str, list[str]]:
    from .home import chore_json
    from .receipts import waiting_requests
    from .recurring import detect

    today = today or date.today()
    lines = []
    chores = [chore_json(c, None, db) for c in db.scalars(select(Chore))] if has_house() else []
    overdue = [c for c in chores if c["status"] == "overdue"]
    due = [c for c in chores if c["status"] == "soon" and c["days_left"] <= 1]
    if overdue:
        lines.append("Overdue: " + ", ".join(c["name"] for c in overdue[:5]))
    if due:
        lines.append("Due today/tomorrow: " + ", ".join(c["name"] for c in due[:5]))
    from .home import needs_buying
    shopping = [i.name for i in db.scalars(select(Item)) if needs_buying(i)] if has_house() else []
    if shopping:
        lines.append(f"Shopping list ({len(shopping)}): " + ", ".join(shopping[:8]) + ("…" if len(shopping) > 8 else ""))
    bills = [r for r in detect(db, None, today) if not r["ended"] and 0 <= r["days_until"] <= 3]
    for r in bills[:5]:
        when = "today" if r["days_until"] == 0 else ("tomorrow" if r["days_until"] == 1 else f"in {r['days_until']} days")
        lines.append(f"{r['name']} ${r['amount']:,.2f} due {when}")
    waiting = len(waiting_requests(db))
    if waiting:
        lines.append(f"{waiting} purchase{'s' if waiting > 1 else ''} waiting for a receipt")
    for v in (db.scalars(select(VaultEntry).where(VaultEntry.expires_on.is_not(None))) if has_house() else []):
        days = (v.expires_on - today).days
        if 0 <= days <= (v.remind_days or 30):
            lines.append(f"{v.name}: {'ends' if v.kind in ('Lease', 'Insurance') else 'warranty ends'} {v.expires_on:%b %d} ({days} days)")
    return ("Today at home", lines)


def run_digest(db: Session, today: date | None = None, client=None) -> bool:
    today = today or date.today()
    title, lines = digest_text(db, today)
    if not lines:
        return False
    return notify(db, f"digest:{today}", title, "\n".join(lines), "/", "digest", "house", 3, client=client)


def run_settle(db: Session, today: date | None = None, client=None) -> bool:
    from .house import month_summary, people

    today = today or date.today()
    if not has_house():
        return False
    prev = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
    m = month_summary(db, prev.year, prev.month)
    if not m["total"]:
        return False
    p = people()
    body = (f"House total ${m['total']:,.2f}. {p['a']}: share ${m['share']['a']:,.2f}, still owes ${m['owed']['a']:,.2f}. "
            f"{p['b']}: share ${m['share']['b']:,.2f}, still owes ${m['owed']['b']:,.2f}.")
    return notify(db, f"settle:{prev:%Y-%m}", f"{prev:%B} settle-up", body, "/house", "settle", "scales", 3, client=client)


def run_wrap(db: Session, now: datetime, client=None) -> int:
    """Sunday-evening (or whenever the person chose) nudge to wrap up the week. Once per week per book."""
    from . import review
    week_bounds = review.week_bounds

    if _raw(db, "notify_wrap") != "true":
        return 0
    if now.weekday() != int(_raw(db, "wrap_day") or 6) or now.hour < int(_raw(db, "wrap_hour") or 18):
        return 0
    start, _ = week_bounds(now.date())
    sent = 0
    for book in ["personal"] + (["house"] if has_house() else []):
        if db.scalar(select(Notification).where(Notification.key == f"u{owner()}:wrap:{book}:{start}")):
            continue
        w = review.week_wrap(db, book, now.date(), float(_raw(db, "large_charge") or 250))
        side = "House " if book == "house" else ""
        bits = [f"${w['spent']:,.0f} spent"]
        if w["savings_rate"] is not None:
            bits.append(f"saved {w['savings_rate']:.0f}%")
        if w["to_review"]:
            bits.append(f"{w['to_review']} to review")
        over = [b["name"] for b in w["budgets"] if b["state"] == "over"]
        if over:
            bits.append("over on " + ", ".join(over[:3]))
        sent += notify(db, f"wrap:{book}:{start}", f"Wrap up your {side.lower()}week".replace("  ", " "),
                       " · ".join(bits) + ".", f"/review?book={book}", "wrap", "spiral_calendar", 3, client=client)
    return sent


def tick(db: Session, now: datetime | None = None, client=None) -> dict:
    """Called every 15 minutes by the scheduler."""
    from .receipts import process_pending

    now = now or datetime.now()
    today = now.date()
    done = {}
    for u in list(db.scalars(select(User).where(User.active.is_not(False)))):
        with acting_as(u):
            digest_due = _raw(db, "notify_digest") == "true" and now.hour >= int(_raw(db, "digest_hour") or 8)
            if digest_due and settings_store.get(db, "last_digest") != today.isoformat():
                settings_store.put(db, "last_digest", today.isoformat())
                db.commit()
                done[f"digest:{u.id}"] = run_digest(db, today, client)
                if today.day == 1 and _raw(db, "notify_settle") == "true":
                    done[f"settle:{u.id}"] = run_settle(db, today, client)
            if run_wrap(db, now, client):
                done[f"wrap:{u.id}"] = True
            try:  # budget plan: switch budgets when the next stage's start month arrives
                from .budget_plans import apply as apply_budget_plan
                apply_budget_plan(db, today, client=client)
            except Exception:
                log.exception("Budget plan update failed")
                db.rollback()
            from .loans import KIND, KINDS, detect_payments, refresh
            for kind in KINDS:  # loans: pick up new payments and add today's interest to the balance (net worth)
                tok = KIND.set(kind)
                try:
                    detect_payments(db)
                    refresh(db, today)
                except Exception:
                    log.exception("%s loan update failed", kind)
                    db.rollback()
                finally:
                    KIND.reset(tok)
            if now.hour >= 9 and settings_store.get(db, "lowbal_checked") != today.isoformat():
                settings_store.put(db, "lowbal_checked", today.isoformat())
                db.commit()
                try:  # bills & paydays: warn before checking runs low
                    from .cashcal import warn
                    if warn(db, today, client):
                        done[f"lowbal:{u.id}"] = True
                except Exception:
                    log.exception("Low-balance check failed")
                    db.rollback()
            try:  # unusual charges (opt-in)
                from .anomalies import alert as anomaly_alert
                if now.hour >= 9 and settings_store.get(db, "anomaly_seen") != today.isoformat():
                    settings_store.put(db, "anomaly_seen", today.isoformat())
                    db.commit()
                    n = anomaly_alert(db, today, client)
                    if n:
                        done[f"anomaly:{u.id}"] = n
            except Exception:
                log.exception("Unusual-charge check failed")
                db.rollback()
            from .budgets import check_alerts
            sent = check_alerts(db, today, client)
            if sent:
                done[f"budgets:{u.id}"] = sent
    hour = int(_raw(db, "receipt_hour") or 3)
    if hour <= now.hour < hour + 3 and settings_store.get(db, "last_receipt_run") != today.isoformat():
        settings_store.put(db, "last_receipt_run", today.isoformat())
        db.commit()
        done["receipts"] = process_pending(db)
        from .receipts import recheck_everyone
        recheck_everyone(db)  # receipts scanned before their charge posted
    return done


def inbox(db: Session, limit: int = 50) -> dict:
    mine = Notification.owner_id == owner()
    rows = list(db.scalars(select(Notification).where(mine).order_by(Notification.created_at.desc(), Notification.id.desc()).limit(limit)))
    unread = db.scalar(select(func.count(Notification.id)).where(mine, Notification.read.is_(False)))
    return {"unread": unread, "items": [{"id": n.id, "title": n.title, "body": n.body, "link": n.link, "kind": n.kind,
                                         "created_at": n.created_at.isoformat() if n.created_at else None,
                                         "read": n.read} for n in rows]}
