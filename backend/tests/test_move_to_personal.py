"""Moving House transactions to the Personal side, and back."""
from sqlalchemy import select

from app.models import Account, Transaction


def _house_purchase(client):
    items = client.get("/api/transactions", params={"book": "house", "limit": 200}).json()["items"]
    return next(t for t in items if t["amount"] < 0 and not t["moved"])


def test_move_house_purchase_to_personal_and_back(client, db):
    t = _house_purchase(client)
    house_before = client.get("/api/transactions", params={"book": "house", "limit": 1}).json()["total"]

    r = client.post("/api/move-to-personal", json={"ids": [t["id"]], "account": ""})
    assert r.status_code == 200, r.text
    assert r.json()["moved"] == 1 and r.json()["account"]
    # gone from House, now on Personal in "Paid from House accounts"
    assert client.get("/api/transactions", params={"book": "house", "limit": 1}).json()["total"] == house_before - 1
    db.expire_all()
    copy = db.scalar(select(Transaction).where(Transaction.source == "moved_house"))
    assert copy is not None and float(copy.amount) == t["amount"] and copy.account.book == "personal"
    assert copy.account.name == "Paid from House accounts"
    mine = client.get("/api/transactions", params={"book": "personal", "limit": 500}).json()["items"]
    assert any(x["id"] == copy.id and x["moved_from_house"] for x in mine)

    # undo puts it back on the House side
    assert client.post("/api/move-to-personal/undo", json={"ids": [copy.id]}).json()["moved_back"] == 1
    assert client.get("/api/transactions", params={"book": "house", "limit": 1}).json()["total"] == house_before
    db.expire_all()
    assert db.get(Transaction, t["id"]).moved_to is None
    acct = db.scalar(select(Account).where(Account.name == "Paid from House accounts"))
    if acct is not None:
        db.delete(acct)
        db.commit()


def test_a_house_copy_from_personal_goes_back_to_its_original(client, db):
    mine = client.get("/api/transactions", params={"book": "personal", "limit": 200}).json()["items"]
    p = next(x for x in mine if x["amount"] < 0 and not x.get("moved_from_house"))
    moved = client.post("/api/move-to-house", json={"ids": [p["id"]], "account": ""}).json()
    assert moved["moved"] == 1
    db.expire_all()
    house_copy = db.get(Transaction, p["id"]).moved_to
    r = client.post("/api/move-to-personal", json={"ids": [house_copy], "account": ""}).json()
    assert r["restored"] == 1
    db.expire_all()
    assert db.get(Transaction, p["id"]).moved_to is None and db.get(Transaction, house_copy) is None
