"""Splits, assets, timeline, investments & retirement, what-if scenarios, debt growth, House forecast, budgets."""
from datetime import date, timedelta
from decimal import Decimal as D

from app.models import Account, BalanceSnapshot, Transaction


def _cats(client):
    return {c["name"]: c["id"] for c in client.get("/api/categories", params={"book": "personal"}).json()}


def test_split_keeps_the_total_and_can_be_undone(client):
    cats = _cats(client)
    txs = client.get("/api/transactions", params={"book": "personal", "limit": 300}).json()["items"]
    t = next(x for x in txs if x["amount"] < -60 and x["category_kind"] == "expense" and not x["pending"])
    q = {"book": "personal", "period": "month", "anchor": t["posted"]}
    before = client.get("/api/stats", params=q).json()["spending"]
    amt = -t["amount"]
    a1 = round(amt * 0.6, 2)
    r = client.put(f"/api/transactions/{t['id']}/split", json={"lines": [{"amount": a1, "category_id": cats["Groceries"]},
                                                                         {"amount": round(amt - a1, 2), "category_id": cats["Shopping"]}]})
    assert r.status_code == 200, r.text
    assert abs(client.get("/api/stats", params=q).json()["spending"] - before) < 0.01
    bad = client.put(f"/api/transactions/{t['id']}/split", json={"lines": [{"amount": 1, "category_id": cats["Groceries"]}, {"amount": 2}]})
    assert bad.status_code == 400
    client.delete(f"/api/transactions/{t['id']}/split")
    assert abs(client.get("/api/stats", params=q).json()["spending"] - before) < 0.01


def test_pending_charges_cant_be_split(client):
    txs = client.get("/api/transactions", params={"book": "personal", "limit": 300}).json()["items"]
    pend = next((x for x in txs if x["pending"]), None)
    if pend:
        r = client.put(f"/api/transactions/{pend['id']}/split", json={"lines": [{"amount": -pend["amount"]}]})
        assert r.status_code == 400


def test_assets_and_upkeep(client):
    two_years_ago = (date.today() - timedelta(days=730)).isoformat()
    a = client.post("/api/assets", json={"name": "Laptop", "kind": "Electronics", "purchased_on": two_years_ago, "price": 2000,
                                         "life_years": 4, "resale_pct": 10}).json()
    assert 900 < a["value_now"] < 1200  # about half its life gone
    txs = client.get("/api/transactions", params={"book": "personal", "limit": 50}).json()["items"]
    cost = next(x for x in txs if x["amount"] < 0)
    a = client.post(f"/api/assets/{a['id']}/costs", json={"ids": [cost["id"]]}).json()
    assert a["upkeep"] == -cost["amount"]


def test_timeline_has_past_and_future(client):
    tl = client.get("/api/timeline").json()
    assert tl["counts"]["past"] > 0 and tl["counts"]["future"] > 0


def test_investments_tax_limits_and_retirement(client):
    roth = next(a for a in client.get("/api/accounts").json() if a["type"] == "investment" and "Roth" in a["name"])
    assert roth["tax_type"] == "roth_ira"
    inv = client.get("/api/wealth/investments").json()
    assert inv["total"] > 0
    client.put("/api/wealth/prefs", json={"birth_year": 1995, "monthly_contribution": 500})
    t = client.get("/api/wealth/tax", params={"year": 2026}).json()
    ira = next(g for g in t["groups"] if "IRA" in g["name"])
    assert ira["limit"]["limit"] == 7500
    r = client.get("/api/wealth/retirement").json()
    assert r["target"] > 0 and "on_track" in r
    assert client.put("/api/wealth/prefs", json={"retire_age": 30}).status_code == 400


def test_scenarios(client):
    base = client.get("/api/scenarios").json()["baseline"]
    assert base["income"] > 0 and base["debts"]
    s = client.post("/api/scenarios/run", json={"items": [{"kind": "extra_debt", "amount": 300}]}).json()
    assert s["scenario"]["interest"] <= s["as_is"]["interest"]
    saved = client.post("/api/scenarios", json={"name": "Extra 300", "items": [{"kind": "extra_debt", "amount": 300}]}).json()
    assert any(x["name"] == "Extra 300" for x in (saved if isinstance(saved, list) else saved.get("saved", [])))


def test_debt_growth_splits_principal_and_interest(client, as_alex, ids):
    db = as_alex
    card = Account(name="Growth Test Visa", type="credit", book="personal", owner_id=ids["alex"], balance=D("-2000"),
                   interest_rate=D("24.99"), is_manual=True)
    db.add(card)
    db.flush()
    m = date.today().replace(day=1) - timedelta(days=40)
    m = m.replace(day=1)
    db.add_all([Transaction(account_id=card.id, posted=m + timedelta(days=3), amount=D("-300"), payee="STORE", description="STORE", source="manual"),
                Transaction(account_id=card.id, posted=m + timedelta(days=20), amount=D("-41.20"), payee="INTEREST CHARGE ON PURCHASES",
                            description="INTEREST CHARGE", source="manual"),
                Transaction(account_id=card.id, posted=m + timedelta(days=25), amount=D("500"), payee="PAYMENT THANK YOU", description="PAYMENT",
                            source="manual")])
    db.commit()
    d = client.get("/api/debt/growth").json()
    row = next(x for x in d["debts"] if x["name"] == "Growth Test Visa")
    i = next(i for i, x in enumerate(d["months"]) if x["month"] == m.strftime("%Y-%m"))
    month = row["months"][i]
    assert month["interest"] == 41.2 and month["payments"] == 500 and month["new_charges"] == 300
    assert abs(month["principal_paid"] - (500 - 41.2)) < 0.01


def test_house_cash_forecast(client):
    d = client.get("/api/calendar", params={"book": "house"}).json()
    assert d["account"] and d["events"]
    client.put("/api/calendar/threshold", json={"amount": 500, "book": "house"})
    assert client.get("/api/calendar", params={"book": "house"}).json()["threshold"] == 500


def test_budgets_history_and_breathing_room(client):
    b = client.get("/api/budgets", params={"book": "personal"}).json()
    assert {"state", "spent", "amount"} <= set(b[0])
    h = client.get("/api/budgets/history", params={"book": "personal"}).json()
    assert h["months"]
    mine = [x for x in b if x["book"] == "personal"]
    r = client.post("/api/budgets/move", json={"from_id": mine[0]["id"], "to_id": mine[1]["id"], "amount": 5})
    assert r.status_code == 200
    moves = client.get("/api/budgets/moves", params={"book": "personal"}).json()
    assert moves


def test_balance_snapshots_drive_net_worth(as_alex, ids, client):
    acct = Account(name="Snapshot Savings", type="savings", book="personal", owner_id=ids["alex"], balance=D("100"), is_manual=True)
    as_alex.add(acct)
    as_alex.flush()
    as_alex.add(BalanceSnapshot(account_id=acct.id, date=date.today(), balance=D("100")))
    as_alex.commit()
    assert client.get("/api/networth").json()["cash"] > 100
