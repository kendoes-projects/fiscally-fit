"""Everything that runs on a timer, in one place, with a run log.

Jobs (times are in the app's time zone, TZ):
  sync        daily at SYNC_HOUR:SYNC_MINUTE  bank sync for everyone (SimpleFIN, then Plaid)
  plaid       every 3 hours                   new purchases from Plaid in between
  sync_retry  hourly for 6 hours after that   retries a SimpleFIN sync that failed (the Bridge is sometimes busy)
  tick        every 15 minutes                reminders and upkeep: daily digest, weekly wrap-up, budget plan stages,
                                              loan interest, low-balance warnings, unusual charges, overnight receipts,
                                              and saving each month's budget limits

Each run is recorded in the job_runs table (kept 30 days) and shown to the admin in Settings → Background jobs."""
import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import delete, select

from . import config, settings_store, sync
from . import db as dbmod
from .access import acting_as
from .models import JobRun, User

log = logging.getLogger("finance")
_sched = None


def _users(db):
    return list(db.scalars(select(User).where(User.active.is_not(False))))


def job_sync(db) -> dict:
    out = {}
    for u in _users(db):
        with acting_as(u):
            try:
                if sync.get_access_url(db):
                    r = sync.run_sync(db)
                    out[f"{u.username}:simplefin"] = (r.get("counts") or {}).get("new", 0) if r.get("ok") else "failed"
            except Exception:  # noqa: BLE001
                db.rollback()
                log.exception("Scheduled sync failed for %s", u.username)
                out[f"{u.username}:simplefin"] = "error"
    return {**out, **job_plaid(db)}


def job_plaid(db) -> dict:
    from . import plaid_sync
    out = {}
    for u in _users(db):
        with acting_as(u):
            try:
                if plaid_sync.has_items(db):
                    r = plaid_sync.sync_mine(db)
                    out[f"{u.username}:plaid"] = r["new"] if not r["failed"] else f"{r['failed']} failed"
            except Exception:  # noqa: BLE001
                db.rollback()
                log.exception("Plaid sync failed for %s", u.username)
                out[f"{u.username}:plaid"] = "error"
    return out


def job_sync_retry(db) -> dict:
    out = {}
    for u in _users(db):
        with acting_as(u):
            try:
                st = json.loads(settings_store.get(db, "last_sync_status") or "{}")
                if st.get("ok") is False and sync.get_access_url(db):
                    out[u.username] = "ok" if sync.run_sync(db).get("ok") else "failed again"
            except Exception:  # noqa: BLE001
                db.rollback()
                log.exception("Sync retry failed for %s", u.username)
                out[u.username] = "error"
    return out


def job_tick(db) -> dict:
    from . import budgets, notify
    budgets.remember_month(db)
    return notify.tick(db) or {}


@dataclass
class Job:
    name: str
    label: str
    fn: Callable
    trigger: dict


def jobs() -> list[Job]:
    retry_hours = ",".join(str((config.SYNC_HOUR + h) % 24) for h in range(1, 7))
    return [
        Job("sync", f"Bank sync (daily at {config.SYNC_HOUR:02d}:{config.SYNC_MINUTE:02d})", job_sync,
            {"hour": config.SYNC_HOUR, "minute": config.SYNC_MINUTE}),
        Job("plaid", "Check Plaid for new purchases (every 3 hours)", job_plaid,
            {"hour": "*/3", "minute": (config.SYNC_MINUTE + 30) % 60}),
        Job("sync_retry", "Retry a failed sync (hourly for 6 hours after)", job_sync_retry,
            {"hour": retry_hours, "minute": config.SYNC_MINUTE}),
        Job("tick", "Reminders & upkeep (every 15 minutes)", job_tick, {"minute": "*/15"}),
    ]


def run(name: str) -> dict:
    """Run one job now and record it."""
    job = next(j for j in jobs() if j.name == name)
    db = dbmod.SessionLocal()
    start, t0 = datetime.now(), time.monotonic()
    ok, summary, error = True, None, None
    try:
        result = job.fn(db)
        summary = json.dumps(result, default=str)[:2000] if result else None
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        ok, error = False, f"{type(exc).__name__}: {exc}"[:2000]
        log.exception("Job %s failed", name)
    finally:
        try:
            db.add(JobRun(job=name, started_at=start, seconds=round(time.monotonic() - t0, 2), ok=ok, summary=summary, error=error))
            db.execute(delete(JobRun).where(JobRun.started_at < datetime.now() - timedelta(days=30)))
            db.commit()
        except Exception:  # noqa: BLE001
            db.rollback()
            log.exception("Couldn't record the run of %s", name)
        db.close()
    if summary and ok:
        log.info("Job %s: %s", name, summary)
    return {"job": name, "ok": ok, "summary": summary, "error": error}


def start() -> None:
    global _sched
    from apscheduler.schedulers.background import BackgroundScheduler
    _sched = BackgroundScheduler(timezone=config.TZ)
    for j in jobs():
        _sched.add_job(run, "cron", args=[j.name], id=j.name, **j.trigger)
    _sched.start()


def stop() -> None:
    global _sched
    if _sched is not None:
        _sched.shutdown(wait=False)
        _sched = None


def status(db, limit: int = 10) -> list[dict]:
    out = []
    for j in jobs():
        nxt = _sched.get_job(j.name).next_run_time if _sched and _sched.get_job(j.name) else None
        runs = db.scalars(select(JobRun).where(JobRun.job == j.name).order_by(JobRun.started_at.desc(), JobRun.id.desc()).limit(limit))
        out.append({"name": j.name, "label": j.label, "next_run": nxt.isoformat() if nxt else None, "running": _sched is not None,
                    "runs": [{"at": r.started_at.isoformat(), "seconds": float(r.seconds or 0), "ok": r.ok, "summary": r.summary,
                              "error": r.error} for r in runs]})
    return out
