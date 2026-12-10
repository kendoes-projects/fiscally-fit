"""A charge moved to House stays moved: re-import, a bank sync, Erase and Start fresh must not bring it back."""
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select

from app.duplicates import absorb
from app.models import Account, Transaction

CSV = "Date,Description,Amount\n2025-04-03,Hardware Barn,-41.17\n"


def _rows(db):
    db.expire_all()
    return list(db.scalars(select(Transaction).where(Transaction.description == "Hardware Barn", Transaction.source == "csv")))


def test_moved_csv_charge_survives_reimport_and_erase(client, db):
    assert client.post("/api/csv/import", json={"text": CSV, "target": None, "use_ai": False}).status_code == 200
    [row] = _rows(db)
    assert client.post("/api/move-to-house", json={"ids": [row.id], "account": ""}).json()["moved"] == 1

    client.post("/api/csv/import", json={"text": CSV, "target": f"acct:{row.account_id}", "use_ai": False})
    assert len(_rows(db)) == 1                      # re-import matched the moved row instead of adding it again

    client.post("/api/csv/erase", json={"confirm": True})
    [kept] = _rows(db)                              # Erase leaves the moved row, hidden
    assert kept.moved_to and kept.duplicate_of
    client.post("/api/csv/import", json={"text": CSV, "target": f"acct:{row.account_id}", "use_ai": False})
    assert len(_rows(db)) == 1


def test_bank_row_takes_over_a_moved_csv_copy(db, ids):
    a = Account(name="Move check", type="checking", book="personal", owner_id=ids["alex"], is_manual=True, balance=Decimal("0"))
    db.add(a)
    db.flush()
    house = Transaction(account_id=a.id, posted=date(2025, 5, 1), amount=Decimal("-9"), description="x", source="moved")
    db.add(house)
    db.flush()
    csv = Transaction(account_id=a.id, posted=date(2025, 5, 1), amount=Decimal("-9"), description="x", source="csv",
                      moved_to=house.id, duplicate_of=house.id)
    bank = Transaction(account_id=a.id, posted=date(2025, 5, 1), amount=Decimal("-9"), description="x", source="simplefin")
    db.add_all([csv, bank])
    db.flush()
    absorb(db, bank, csv)
    assert bank.moved_to == house.id and bank.duplicate_of == house.id   # the bank row is hidden, not counted twice
    assert csv.moved_to is None and csv.duplicate_of == bank.id
    assert db.scalar(select(func.count(Transaction.id)).where(Transaction.moved_to == house.id)) == 1
    db.rollback()
