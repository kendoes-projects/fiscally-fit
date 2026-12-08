"""The double-check before an import: compares the file with what's already in Fiscally Fit."""
from sqlalchemy import delete, select

from app.models import Account, Transaction

FIRST = ("Date,Account,Payee,Description,Amount,Category\n"
         "2025-02-03,Check Test Card,Corner Cafe,CORNER CAFE 123,-12.50,Dining\n"
         "2025-02-10,Check Test Card,Book Nook,BOOK NOOK,-30.00,Shopping\n")


def test_check_compares_file_with_existing_data(client, db):
    r = client.post("/api/csv/import", json={"text": FIRST, "use_ai": False, "target": "new:Check Test Card"})
    assert r.status_code == 200, r.text
    acct = db.scalar(select(Account).where(Account.name == "Check Test Card"))
    target = f"acct:{acct.id}"

    # the same file again: everything already here, nothing to add, no warnings
    same = client.post("/api/csv/check", json={"text": FIRST, "target": target}).json()
    assert same["summary"]["new"] == 0 and same["summary"]["existing"] == 2
    feb = same["months"][0]
    assert feb["month"] == "2025-02" and feb["already_total"] == feb["file_total"] == -42.5 and not feb["flag"]

    # the cafe charge reworded and moved 3 days: it wouldn't match, and the month already adds up, so it's flagged
    moved = FIRST.replace("2025-02-03,Check Test Card,Corner Cafe,CORNER CAFE 123", "2025-02-06,Check Test Card,Cafe,SQ *CAFE")
    chk = client.post("/api/csv/check", json={"text": moved, "target": target}).json()
    assert chk["summary"]["new"] == 1
    assert "twice" in chk["months"][0]["flag"]

    # downloads
    rows = client.post("/api/csv/check", json={"text": moved, "target": target, "download": "rows"})
    assert rows.headers["content-type"].startswith("text/csv") and "Will be added" in rows.text and "Already in Fiscally Fit" in rows.text
    months = client.post("/api/csv/check", json={"text": moved, "target": target, "download": "months"})
    assert "Month total after import" in months.text.splitlines()[0]

    db.execute(delete(Transaction).where(Transaction.account_id == acct.id))
    db.execute(delete(Account).where(Account.id == acct.id))
    db.commit()
