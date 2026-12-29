"""CSV import, bank sync replacing CSV rows, the CSV clean-up, and re-importing the same file."""
from datetime import UTC, date, datetime
from decimal import Decimal as D

import pytest
from sqlalchemy import select

from app import csv_import as CI
from app import duplicates as DUP
from app import sync
from app.models import Account, Transaction

CSV = ("Date,Description,Amount,Category,Account\n"
       "2025-11-28,Clothing Shop Distribution Los Angeles Ca,-18.08,Shopping,Everyday Card\n"
       "2025-11-27,Megamart,-40.00,Shopping,Everyday Card\n"
       "2025-11-26,Corner Coffee,-4.50,Restaurants,Everyday Card\n")


@pytest.fixture
def card(as_alex, ids):
    a = Account(name="Everyday Card", institution="American Express", book="personal", owner_id=ids["alex"], type="credit",
                simplefin_id=f"amex-{datetime.now().timestamp()}", balance=0)
    as_alex.add(a)
    as_alex.commit()
    return a


def test_csv_import_then_bank_sync_keeps_your_edits(as_alex, card):
    db = as_alex
    amap = {"Everyday Card": f"acct:{card.id}"}
    pv = CI.preview(db, CSV, "export.csv", acct_map=amap)
    assert pv["to_import"] == 3
    r = CI.run_import(db, CSV, None, None, pv["target"], {c["name"]: c["map"] for c in pv["file_categories"]}, amap, use_ai=False)
    assert r["added"] == 3
    row = db.scalar(select(Transaction).where(Transaction.account_id == card.id, Transaction.amount == D("-18.08")))
    row.notes = "Hoodie"
    db.commit()
    ts = lambda d: int(datetime(2025, 11, d, 12, tzinfo=UTC).timestamp())  # noqa: E731
    data = {"accounts": [{"id": card.simplefin_id, "name": "Everyday Card", "balance": "-36.16", "transactions": [
        {"id": "s1", "posted": ts(28), "amount": "-18.08", "description": "CLOTHINGSHOP.COM"},
        {"id": "s2", "posted": ts(28), "amount": "-18.08", "description": "CLOTHINGSHOP.COM"}]}]}  # two real charges
    c = sync.import_account_set(db, data, date(2025, 11, 1))
    db.commit()
    assert c["new"] == 2 and c["replaced_csv"] == 1
    bank = list(db.scalars(select(Transaction).where(Transaction.account_id == card.id, Transaction.source == "simplefin")))
    assert any(t.notes == "Hoodie" for t in bank)
    pv2 = CI.preview(db, CSV, "export.csv", acct_map=amap)
    assert pv2["to_import"] == 0


def test_csv_cleanup_and_undo(as_alex, card):
    db = as_alex
    db.add_all([
        Transaction(account_id=card.id, simplefin_id="c9", posted=date(2025, 10, 10), amount=D("-55.20"), description="AMAZON MKTPLACE",
                    payee="Amazon", source="simplefin"),
        Transaction(account_id=card.id, posted=date(2025, 10, 11), amount=D("-55.20"), description="Amazon", payee="Amazon",
                    source="csv", reviewed=True),
        Transaction(account_id=card.id, simplefin_id="c10", posted=date(2025, 10, 15), amount=D("-9.99"), description="VIDEOHUB",
                    payee="Videohub", source="simplefin"),
        Transaction(account_id=card.id, simplefin_id="c11", posted=date(2025, 10, 15), amount=D("-9.99"), description="VIDEOHUB",
                    payee="Videohub", source="simplefin")])
    db.commit()
    assert DUP.csv_cleanup(db, "personal")["count"] >= 1
    r = DUP.csv_cleanup(db, "personal", apply=True)
    vh = db.query(Transaction).filter(Transaction.account_id == card.id, Transaction.description == "VIDEOHUB",
                                      Transaction.duplicate_of.is_(None)).count()
    assert vh == 2  # two bank rows are two real charges
    assert DUP.undo_cleanup(db, r["hidden_ids"]) == r["count"]
    assert all(db.get(Transaction, i).duplicate_of is None for i in r["hidden_ids"])  # visible again
    assert DUP.csv_cleanup(db, "personal")["count"] == 0  # and remembered as "not duplicates"


def test_csv_preview_endpoint(client):
    r = client.post("/api/csv/preview", json={"text": CSV, "filename": "export.csv"})
    assert r.status_code == 200
    body = r.json()
    assert body["count"] == 3 and body["file_accounts"]


def test_payee_from_a_bank_transfer_line():
    from app.rules import clean_payee
    assert clean_payee("ORIG CO NAME:Birch Realty CO ENTRY DESCR:WEB PMTS SEC:WEB ORIG ID:123456") == "Birch Realty"
    assert clean_payee("ORIG CO NAME:Discover (CONA) CO ENTRY DESCR:PREARRANGE SEC:PPD") == "Discover Cona"
    assert clean_payee("COFFEE CO ENTRY 12") == "Coffee Co Entry 12"
