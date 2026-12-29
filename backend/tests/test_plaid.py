"""Plaid against a fake Plaid server: keys, Link, first sync (paged), pending → posted, edits kept, login-required,
update mode, liabilities, overlap with an existing bank connection, switching, disconnecting."""
import json
from datetime import date, timedelta

import httpx
import pytest
from sqlalchemy import select

from app import plaid_sync as P
from app.models import Account, PlaidItem, Transaction

T = date.today()


class FakePlaid:
    def __init__(self):
        self.round = 1

    def __call__(self, req):
        b = json.loads(req.content)
        path = req.url.path
        assert b["client_id"] == "cid" and b["secret"] == "s3cr3t-value"
        if path == "/institutions/get":
            return httpx.Response(200, json={"institutions": []})
        if path == "/link/token/create":
            return httpx.Response(200, json={"link_token": "link-x"})
        if path == "/item/public_token/exchange":
            return httpx.Response(200, json={"access_token": "access-1", "item_id": "item-1"})
        if path == "/accounts/get":
            if self.round == 3:
                return httpx.Response(400, json={"error_code": "ITEM_LOGIN_REQUIRED", "error_message": "login", "display_message": None})
            return httpx.Response(200, json={"item": {"institution_id": "ins_3"}, "accounts": [
                {"account_id": "chk", "name": "Plaid Checking", "mask": "1029", "type": "depository", "subtype": "checking",
                 "balances": {"current": 1200.5, "available": 1100, "iso_currency_code": "USD"}},
                {"account_id": "cc", "name": "Plaid Card", "mask": "3333", "type": "credit", "subtype": "credit card",
                 "balances": {"current": 410.25, "iso_currency_code": "USD"}}]})
        if path == "/transactions/sync":
            cur = b.get("cursor")
            if self.round == 1:
                if not cur:
                    return httpx.Response(200, json={"added": [
                        {"transaction_id": "t1", "account_id": "chk", "amount": 12.34, "date": str(T - timedelta(days=3)), "name": "COFFEE 123",
                         "merchant_name": "Corner Coffee", "pending": False},
                        {"transaction_id": "t2", "account_id": "cc", "amount": 50, "date": str(T - timedelta(days=1)), "name": "QUICKFUEL",
                         "pending": True}], "modified": [], "removed": [], "next_cursor": "c1", "has_more": True})
                return httpx.Response(200, json={"added": [
                    {"transaction_id": "t3", "account_id": "chk", "amount": -2000, "date": str(T - timedelta(days=2)), "name": "PAYROLL",
                     "pending": False}], "modified": [], "removed": [], "next_cursor": "c2", "has_more": False})
            if cur == "c3":
                return httpx.Response(200, json={"added": [], "modified": [], "removed": [], "next_cursor": "c3", "has_more": False})
            return httpx.Response(200, json={
                "added": [{"transaction_id": "t2p", "account_id": "cc", "amount": 50, "date": str(T), "name": "QUICKFUEL", "pending": False,
                           "pending_transaction_id": "t2"}],
                "modified": [{"transaction_id": "t1", "account_id": "chk", "amount": 13.34, "date": str(T - timedelta(days=3)),
                              "name": "COFFEE 123", "pending": False}],
                "removed": [{"transaction_id": "t2"}], "next_cursor": "c3", "has_more": False})
        if path == "/liabilities/get":
            return httpx.Response(200, json={"liabilities": {"credit": [{"account_id": "cc", "aprs": [
                {"apr_type": "purchase_apr", "apr_percentage": 24.99}], "minimum_payment_amount": 35}], "student": [], "mortgage": []}})
        if path == "/item/remove":
            return httpx.Response(200, json={})
        return httpx.Response(404, json={"error_code": "X", "error_message": path})


@pytest.fixture
def fake(monkeypatch):
    f = FakePlaid()
    real = httpx.Client
    monkeypatch.setattr(P, "_client", lambda: real(transport=httpx.MockTransport(f)))
    return f


def test_plaid_end_to_end(client, db, fake):
    assert client.post("/api/plaid/link-token").status_code == 400  # no keys yet
    r = client.put("/api/plaid/settings", json={"client_id": "cid", "secret": "s3cr3t-value", "env": "production"}).json()
    assert r["ok"] and r["configured"] and "s3cr3t-value" not in json.dumps(r)
    assert client.post("/api/plaid/link-token").json()["link_token"] == "link-x"
    r = client.post("/api/plaid/exchange", json={"public_token": "public-1", "institution": {"institution_id": "ins_3", "name": "Test Bank"}}).json()
    assert r["sync"]["ok"] and r["sync"]["counts"]["new"] == 3
    item = db.scalar(select(PlaidItem))
    assert item.access_token != "access-1" and item.cursor == "c2"
    cc = db.scalar(select(Account).where(Account.simplefin_id == "plaid:cc"))
    assert float(cc.balance) == -410.25 and float(cc.interest_rate) == 24.99 and float(cc.monthly_payment) == 35
    chk = db.scalar(select(Account).where(Account.simplefin_id == "plaid:chk"))
    assert chk.hidden  # "••1029" is already coming in from the other bank connection
    t1 = db.scalar(select(Transaction).where(Transaction.simplefin_id == "plaid:t1"))
    assert float(t1.amount) == -12.34 and t1.source == "plaid" and t1.payee == "Corner Coffee"
    pend = db.scalar(select(Transaction).where(Transaction.simplefin_id == "plaid:t2"))
    pend.notes = "gas for trip"
    pend.for_month = T.replace(day=1)
    db.commit()
    fake.round = 2
    client.post("/api/sync")
    db.expire_all()
    assert db.scalar(select(Transaction).where(Transaction.simplefin_id == "plaid:t2")) is None
    posted = db.scalar(select(Transaction).where(Transaction.simplefin_id == "plaid:t2p"))
    assert posted.notes == "gas for trip" and not posted.pending
    assert posted.for_month == T.replace(day=1)  # the month you picked while it was pending
    assert float(db.scalar(select(Transaction).where(Transaction.simplefin_id == "plaid:t1")).amount) == -13.34
    assert client.delete(f"/api/transactions/{posted.id}").status_code == 400  # bank rows can't be deleted
    fake.round = 3
    iid = client.get("/api/plaid").json()["items"][0]["id"]
    assert client.post(f"/api/plaid/items/{iid}/sync").json().get("needs_login")
    assert client.get("/api/plaid").json()["items"][0]["status"] == "needs_login"
    st = client.get("/api/simplefin/status").json()
    assert st["needs_login"] == ["Test Bank"] and st["updated_at"]
    assert client.post("/api/plaid/link-token", params={"item_id": iid}).json()["link_token"] == "link-x"
    fake.round = 2
    assert client.post(f"/api/plaid/items/{iid}/reconnected").json()["ok"]
    # switch the overlapping checking account over to Plaid
    sf = db.scalar(select(Account).where(Account.simplefin_id == "demo-chk"))
    n_sf = db.query(Transaction).filter(Transaction.account_id == sf.id).count()
    r = client.post("/api/plaid/switch", params={"plaid_account": chk.id, "simplefin_account": sf.id}).json()
    db.expire_all()
    assert not db.get(Account, chk.id).hidden and db.get(Account, sf.id).hidden
    assert r["matched"] + r["moved"] <= n_sf
    assert client.delete(f"/api/plaid/items/{iid}").json()["ok"] and client.get("/api/plaid").json()["items"] == []
    assert db.scalar(select(Transaction).where(Transaction.simplefin_id == "plaid:t1")) is not None  # history kept
    # put the demo account back for other tests
    db.get(Account, sf.id).hidden = False
    db.get(Account, chk.id).hidden = True
    db.commit()
