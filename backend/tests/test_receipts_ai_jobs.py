"""Receipt recheck, the full review with a fake AI model, background jobs, and the demo generator itself."""
import json
from datetime import date, datetime, timedelta
from decimal import Decimal as D

from sqlalchemy import func, select

from app import ai, scheduler
from app.models import Account, JobRun, Receipt, Transaction


def test_receipt_recheck(client, as_alex, ids):
    db = as_alex
    today = date.today()
    card = db.scalar(select(Account).where(Account.simplefin_id == "demo-card"))
    mk = lambda **kw: Receipt(owner_id=ids["alex"], image=b"x", content_type="image/jpeg", status="done",  # noqa: E731
                              uploaded_at=datetime.now() - timedelta(days=3), **kw)
    early = mk(merchant="Hilltop Hardware", receipt_date=today - timedelta(days=3), total=D("47.13"))
    tipped = mk(merchant="Olive Grove Bistro", receipt_date=today - timedelta(days=4), total=D("60.00"))
    mine = mk(merchant="Corner Pharmacy", receipt_date=today - timedelta(days=2), total=D("9.71"))
    blurry = mk(merchant=None, receipt_date=None, total=None)
    blurry.status = "failed"
    pend = Transaction(account_id=card.id, posted=today - timedelta(days=4), amount=D("-60.00"), description="OLIVE GROVE BISTRO",
                       payee="Olive Grove Bistro", pending=True, source="simplefin")
    db.add_all([early, tipped, mine, blurry, pend])
    db.flush()
    tipped.transaction_id, mine.link_manual = pend.id, True
    db.commit()
    db.delete(db.get(Transaction, pend.id))  # the pending charge gets replaced when it posts…
    db.add_all([Transaction(account_id=card.id, posted=today - timedelta(days=1), amount=D("-47.13"), description="HILLTOP HARDWARE 12",
                            payee="Hilltop Hardware", source="simplefin"),
                Transaction(account_id=card.id, posted=today - timedelta(days=2), amount=D("-72.00"), description="OLIVE GROVE BISTRO",
                            payee="Olive Grove Bistro", source="simplefin"),  # …with the tip added
                Transaction(account_id=card.id, posted=today - timedelta(days=2), amount=D("-72.00"), description="QUICKFUEL",
                            payee="QuickFuel", source="simplefin"),
                Transaction(account_id=card.id, posted=today - timedelta(days=1), amount=D("-9.71"), description="CORNER PHARMACY",
                            payee="Corner Pharmacy", source="simplefin")])
    db.commit()
    client.post("/api/receipts/recheck", json={"days": 35})
    db.expire_all()
    link = lambda r: db.get(Transaction, db.get(Receipt, r.id).transaction_id) if db.get(Receipt, r.id).transaction_id else None  # noqa: E731
    assert link(early).payee == "Hilltop Hardware"
    assert link(tipped).payee == "Olive Grove Bistro" and not link(tipped).pending
    assert db.get(Receipt, mine.id).transaction_id is None  # you unlinked it yourself
    assert db.get(Receipt, blurry.id).status == "failed"
    r = client.post("/api/receipts/recheck", json={"days": 35, "reread": True}).json()
    db.expire_all()
    assert r["queued"] >= 1 and db.get(Receipt, blurry.id).status == "waiting"


def test_full_review_with_fake_model(client, monkeypatch):
    seen = {}

    def fake(db, system, user, schema=None, **k):
        seen["user"] = user
        return json.dumps({"summary": "ok", "trends": [], "opportunities": [], "data_issues": [],
                           "fixes": [{"payee": "corner coffee", "kind": "category", "from": "any", "to": "Dining", "reason": "coffee"}]})

    monkeypatch.setattr(ai, "cloud_chat", fake)
    monkeypatch.setattr(ai, "cloud_settings", lambda db: {"ready": True, "model": "fake", "provider": "x"})
    r = client.post("/api/full-review", json={"book": "personal"})
    assert r.status_code == 200, r.text
    assert "CARD PAYMENTS & TRANSFERS CHECK" in seen["user"]
    assert r.json()["summary"] == "ok"


def test_jobs_run_and_are_logged(client, db):
    before = db.scalar(select(func.count(JobRun.id)))
    r = client.post("/api/system/jobs/tick/run").json()
    assert r["ok"], r["error"]
    assert db.scalar(select(func.count(JobRun.id))) == before + 1
    jobs = {j["name"]: j for j in client.get("/api/system/jobs").json()["jobs"]}
    assert set(jobs) == {"sync", "plaid", "sync_retry", "tick"} and jobs["tick"]["runs"]
    assert client.post("/api/system/jobs/nope/run").status_code == 404
    assert scheduler.run("sync_retry")["ok"]


def test_demo_data_is_sensible(db):
    n = db.scalar(select(func.count(Transaction.id)))
    assert n > 250
    assert db.scalar(select(func.count(Transaction.id)).where(Transaction.category_id.is_(None))) < n * 0.05
    names = {a.name for a in db.scalars(select(Account))}
    assert {"Everyday Checking ••1029", "Joint Checking ••7310", "Roth IRA"} <= names
