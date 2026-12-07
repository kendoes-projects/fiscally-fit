"""Erasing imported history: counts first, then removes only what an import brought in."""
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select

from app.models import Account, BalanceSnapshot, InvestmentFlow, Transaction

CSV = b"Date,Description,Amount\n2025-03-02,Corner Bakery,-8.25\n2025-03-09,Corner Bakery,-6.10\n"


def _csv_count(db):
    db.expire_all()
    return db.scalar(select(func.count(Transaction.id)).where(Transaction.source == "csv"))


def test_csv_history_can_be_counted_and_erased(client, db):
    before_bank = db.scalar(select(func.count(Transaction.id)).where(Transaction.source != "csv"))
    r = client.post("/api/csv/import", json={"text": CSV.decode(), "target": None, "use_ai": False})
    assert r.status_code == 200, r.text
    n = _csv_count(db)
    assert n >= 2
    summary = client.get("/api/csv/history").json()["accounts"]
    assert sum(a["count"] for a in summary) == n
    preview = client.post("/api/csv/erase", json={}).json()
    assert preview["transactions"] == n and _csv_count(db) == n      # preview removes nothing
    done = client.post("/api/csv/erase", json={"confirm": True}).json()
    assert done["transactions"] == n and _csv_count(db) == 0
    db.expire_all()
    assert db.scalar(select(func.count(Transaction.id)).where(Transaction.source != "csv")) == before_bank


def test_growth_history_erase_keeps_newer_values(client, db, ids):
    a = Account(name="Erase IRA", type="investment", book="personal", owner_id=ids["alex"], is_manual=True,
                hidden=False, tax_type="roth_ira", balance=Decimal("300"))
    db.add(a)
    db.flush()
    db.add_all([BalanceSnapshot(account_id=a.id, date=date(2018, 12, 31), balance=Decimal("100")),
                BalanceSnapshot(account_id=a.id, date=date(2019, 12, 31), balance=Decimal("200")),
                BalanceSnapshot(account_id=a.id, date=date(2026, 1, 31), balance=Decimal("300")),
                InvestmentFlow(account_id=a.id, date=date(2019, 12, 31), amount=Decimal("90"))])
    db.commit()
    url = f"/api/wealth/growth/accounts/{a.id}/erase"
    assert client.post(url, json={"before": "2020-01-01"}).json() == {"contributions": 1, "values": 2}
    client.post(url, json={"before": "2020-01-01", "confirm": True})
    db.expire_all()
    left = [s.date for s in db.scalars(select(BalanceSnapshot).where(BalanceSnapshot.account_id == a.id))]
    assert left == [date(2026, 1, 31)]
    assert not db.scalars(select(InvestmentFlow).where(InvestmentFlow.account_id == a.id)).all()
    db.execute(BalanceSnapshot.__table__.delete().where(BalanceSnapshot.account_id == a.id))
    db.delete(a)
    db.commit()
