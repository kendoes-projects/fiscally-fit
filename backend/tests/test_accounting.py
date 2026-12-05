"""The money rules that matter most: nothing counted twice, refunds net out, safe-to-spend math, people's data kept apart."""
from datetime import date, timedelta
from decimal import Decimal as D

from sqlalchemy import select

from app import anomalies, cashcal, safe_spend, transfers
from app.models import Account, Category, Transaction
from app.stats import summarize

M0 = date(2025, 3, 1)  # a month the demo data doesn't touch


def _cat(db, uid, name):
    return db.scalar(select(Category).where(Category.book == "personal", Category.owner_id == uid, Category.name == name))


def _accounts(db, uid):
    chk = Account(name="Test Checking", type="checking", book="personal", owner_id=uid, balance=D("1000"), is_manual=True)
    card = Account(name="Test Visa", institution="Test Visa", type="credit", book="personal", owner_id=uid, balance=D("0"), is_manual=True)
    db.add_all([chk, card])
    db.flush()
    return chk, card


def test_card_purchase_and_payment_count_once(as_alex, ids):
    db = as_alex
    chk, card = _accounts(db, ids["alex"])
    shop = _cat(db, ids["alex"], "Shopping")
    buy = Transaction(account_id=card.id, posted=M0 + timedelta(days=4), amount=D("-100"), payee="STORE 1234", description="STORE",
                      category_id=shop.id, source="manual", category_manual=True)
    out = Transaction(account_id=chk.id, posted=M0 + timedelta(days=19), amount=D("-100"), payee="VISA CARD EPAY",
                      description="ONLINE PAYMENT VISA CARD", source="manual")
    into = Transaction(account_id=card.id, posted=M0 + timedelta(days=20), amount=D("100"), payee="PAYMENT THANK YOU",
                       description="PAYMENT THANK YOU", source="manual")
    db.add_all([buy, out, into])
    db.commit()
    transfers.detect(db, since=M0, owner_id=ids["alex"])
    db.expire_all()
    rows = list(db.scalars(select(Transaction).where(Transaction.id.in_([buy.id, out.id, into.id]))))
    spent = sum((t.amount for t in rows if t.category and t.category.kind == "expense"), D(0))
    assert spent == D("-100")
    assert db.get(Transaction, out.id).category.kind == "transfer"


def test_refund_nets_spending_down(as_alex, ids):
    db = as_alex
    chk, card = _accounts(db, ids["alex"])
    shop = _cat(db, ids["alex"], "Shopping")
    m = date(2025, 4, 1)
    db.add(Transaction(account_id=card.id, posted=m + timedelta(days=2), amount=D("-100"), payee="STORE", description="STORE",
                       category_id=shop.id, source="manual", category_manual=True))
    db.commit()
    before = next(x["amount"] for x in summarize(db, "personal", m, date(2025, 5, 1))["by_category"] if x["name"] == "Shopping")
    db.add(Transaction(account_id=card.id, posted=m + timedelta(days=9), amount=D("20"), payee="STORE", description="STORE REFUND",
                       category_id=shop.id, source="manual", category_manual=True))
    db.commit()
    after = next(x["amount"] for x in summarize(db, "personal", m, date(2025, 5, 1))["by_category"] if x["name"] == "Shopping")
    assert round(before - after, 2) == 20.0


def test_payment_to_card_not_in_app_stays_spending(as_alex, ids):
    db = as_alex
    chk, _ = _accounts(db, ids["alex"])
    m = date(2025, 6, 1)
    db.add(Transaction(account_id=chk.id, posted=m + timedelta(days=24), amount=D("-250"), payee="BARCLAYCARD US ONLINE PAYMENT",
                       description="BARCLAY CARD PAYMENT", source="manual"))
    db.add(Transaction(account_id=chk.id, posted=m + timedelta(days=25), amount=D("-80"), payee="DISCOVER E-PAYMENT",
                       description="DISCOVER E-PAYMENT", source="manual"))
    db.add(Account(name="Discover it Card", institution="Discover", type="credit", book="personal", owner_id=ids["alex"], balance=D("0"),
                   is_manual=True))
    db.commit()
    transfers.detect(db, since=m, owner_id=ids["alex"])
    db.expire_all()
    rows = {t.payee: (t.category.name if t.category else None)
            for t in db.scalars(select(Transaction).where(Transaction.account_id == chk.id, Transaction.posted >= m))}
    assert rows["BARCLAYCARD US ONLINE PAYMENT"] is None
    assert rows["DISCOVER E-PAYMENT"] == "Transfers"


def test_safe_to_spend_example(as_alex, monkeypatch):
    """$3,250 in checking, $1,450 of bills before payday, a $300 cushion and a $500 set-aside hold → $825."""
    today = date.today()
    days, bal = [], 3250.0
    for i in range(1, 8):
        ev = [{"name": "Rent+bills", "amount": -1450.0, "kind": "bill"}] if i == 2 else \
             [{"name": "Paycheck", "amount": 2500.0, "kind": "payday"}] if i == 7 else []
        bal += sum(e["amount"] for e in ev) - 25.0
        days.append({"date": (today + timedelta(days=i)).isoformat(), "balance": round(bal, 2), "events": ev})
    monkeypatch.setattr(cashcal, "build", lambda *a, **k: {"days": days, "threshold": 300.0, "accounts": [], "daily_spending": 25.0,
                                                          "account": {"id": 1, "name": "Chk", "balance": 3250.0, "as_of": today.isoformat()}})
    monkeypatch.setattr(safe_spend, "_set_aside_hold", lambda db, t: (500.0, [{"name": "Insurance", "amount": 500.0}]))
    assert safe_spend.compute(as_alex, horizon="payday")["safe"] == 825.0


def test_safe_to_spend_never_negative(as_alex, monkeypatch):
    today = date.today()
    monkeypatch.setattr(cashcal, "build", lambda *a, **k: {
        "days": [{"date": (today + timedelta(days=1)).isoformat(), "balance": -50.0, "events": []}], "threshold": 300.0,
        "account": {"id": 1, "name": "Chk", "balance": 0, "as_of": today.isoformat()}, "accounts": [], "daily_spending": 0})
    r = safe_spend.compute(as_alex, horizon="7")
    assert r["safe"] == 0 and r["reason"]


def test_unusual_charges(as_alex, ids):
    db = as_alex
    chk, _ = _accounts(db, ids["alex"])
    subs = _cat(db, ids["alex"], "Subscriptions")
    today = date.today()
    t0 = today - timedelta(days=100)
    for k in range(3):
        db.add(Transaction(account_id=chk.id, posted=t0 + timedelta(days=30 * k), amount=D("-9.99"), payee="VIDEOHUB", description="VIDEOHUB",
                           category_id=subs.id, source="manual", category_manual=True))
    db.add(Transaction(account_id=chk.id, posted=t0 + timedelta(days=90), amount=D("-12.99"), payee="VIDEOHUB", description="VIDEOHUB",
                       category_id=subs.id, source="manual", category_manual=True))
    for _ in range(2):
        db.add(Transaction(account_id=chk.id, posted=today - timedelta(days=2), amount=D("-64.20"), payee="BEST PIZZA", description="BEST PIZZA",
                           category_id=subs.id, source="manual", category_manual=True))
    db.commit()
    kinds = {f["kind"] for f in anomalies.find(db, "personal")}
    assert {"price_up", "double_charge"} <= kinds


def test_house_statement_matches_settle_up(client):
    m = date.today().replace(day=1) - timedelta(days=1)
    st = client.get("/api/statement", params={"book": "house", "month": m.strftime("%Y-%m")}).json()
    hm = client.get("/api/house/month", params={"year": m.year, "month": m.month}).json()
    assert st["summary"]["total"] == hm["total"] and st["summary"]["owed"] == hm["owed"]
    assert hm["total"] > 0


def test_personal_statement_has_a_score(client):
    m = date.today().replace(day=1) - timedelta(days=1)
    ps = client.get("/api/statement", params={"book": "personal", "month": m.strftime("%Y-%m")}).json()
    assert ps["health"]["score"] is not None


def test_people_cant_touch_each_others_data(client, client_sam):
    mine = [b for b in client.get("/api/budgets", params={"book": "personal"}).json() if b["book"] == "personal"]
    assert len(mine) >= 2
    r = client_sam.post("/api/budgets/move", json={"from_id": mine[0]["id"], "to_id": mine[1]["id"], "amount": 5})
    assert r.status_code == 400
    sam_accounts = {a["label"] for a in client_sam.get("/api/accounts").json()}
    assert not any("Rewards Card" in a for a in sam_accounts)
    alex_tx = client.get("/api/transactions", params={"book": "personal", "limit": 1}).json()["items"][0]
    assert client_sam.patch(f"/api/transactions/{alex_tx['id']}", json={"notes": "x"}).status_code in (403, 404)
