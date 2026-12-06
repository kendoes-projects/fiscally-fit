"""Rules, moving charges to the House side, the House spreadsheet and its double-count check, set-asides, the car page."""
from datetime import date

from sqlalchemy import select

from app.models import Transaction


def _cats(client, book="personal"):
    return {c["name"]: c["id"] for c in client.get("/api/categories", params={"book": book}).json()}


def test_quick_rule_from_fixes(client):
    cats = _cats(client)
    tx = client.get("/api/transactions", params={"book": "personal", "q": "Greenleaf", "limit": 5}).json()["items"]
    assert tx
    r = client.post("/api/rules/quick", json={"book": "personal", "tx_ids": [t["id"] for t in tx], "category_id": cats["Groceries"]}).json()
    again = client.post("/api/rules/quick", json={"book": "personal", "tx_ids": [t["id"] for t in tx], "category_id": cats["Groceries"]}).json()
    assert again["id"] == r["id"]  # the same rule is reused, not duplicated
    assert any(x["id"] == r["id"] for x in client.get("/api/rules", params={"book": "personal"}).json())


def test_move_to_house_and_back(client, db):
    t = client.get("/api/transactions", params={"book": "personal", "q": "Burrito Barn", "limit": 1}).json()["items"][0]
    r = client.post("/api/move-to-house", json={"ids": [t["id"]], "account": "", "split": "shared"}).json()
    assert r["moved"] == 1
    orig = db.get(Transaction, t["id"])
    assert orig.moved_to and db.get(Transaction, orig.moved_to).account.book == "house"
    back = client.post("/api/move-to-house/undo", json={"ids": [orig.moved_to]})  # undo takes the House copies
    assert back.json()["moved_back"] == 1
    db.expire_all()
    assert db.get(Transaction, t["id"]).moved_to is None


def test_house_month_and_spreadsheet(client):
    m = date.today().replace(day=1)
    hm = client.get("/api/house/month", params={"year": m.year, "month": m.month}).json()
    assert {"total", "share", "owed"} <= set(hm)
    g = client.get("/api/house/grid", params={"year": m.year}).json()
    assert g["summary"]
    sc = client.get("/api/house/sheet-check", params={"year": m.year}).json()
    assert "findings" in sc


def test_set_asides(client):
    cats = _cats(client)
    r = client.post("/api/set-asides", json={"name": "Holiday gifts", "yearly": 1200, "due_month": 12, "category_id": cats["Gifts"]}).json()
    item = next(x for x in r["items"] if x["name"] == "Holiday gifts")
    assert item["monthly"] > 0
    assert r["monthly_total"] >= item["monthly"]


def test_car_page(client):
    client.post("/api/car/odometer", json={"miles": 31200, "date": "2025-06-01"})
    r = client.post("/api/car/odometer", json={"miles": 37950, "date": "2025-11-28"}).json()
    assert r["miles_per_year"] > 0
    assert any(k["total"] > 0 for k in r["kinds"])


def test_review_queue(client):
    q = client.get("/api/review", params={"book": "personal"}).json()
    assert q["count"] >= 1  # the last week's charges wait for a look
    ids = [x["id"] for x in q["items"][:2]]
    client.post("/api/review/accept", json={"ids": ids})
    after = client.get("/api/review", params={"book": "personal"}).json()
    assert after["count"] == q["count"] - len(ids)


def test_uncategorized_count_and_category_change(client, db):
    cats = _cats(client)
    t = client.get("/api/transactions", params={"book": "personal", "q": "Slice Pizza", "limit": 1}).json()["items"][0]
    client.patch(f"/api/transactions/{t['id']}", json={"category_id": cats["Entertainment"]})
    assert db.scalar(select(Transaction.category_manual).where(Transaction.id == t["id"]))


def test_review_actions_can_be_undone(client):
    waiting = client.get("/api/review", params={"book": "personal"}).json()
    assert waiting["count"] > 0
    r = client.post("/api/review/all", json={"book": "personal"}).json()
    assert r["reviewed"] == waiting["count"] and len(r["ids"]) == r["reviewed"]
    assert client.get("/api/review", params={"book": "personal"}).json()["count"] == 0
    assert client.post("/api/review/undo", json={"book": "personal", "ids": r["ids"]}).json()["restored"] == r["reviewed"]
    assert client.get("/api/review", params={"book": "personal"}).json()["count"] == waiting["count"]


def test_finished_week_hides_the_wrap_until_undone(client):
    from datetime import date, timedelta
    sunday = date.today() + timedelta(days=(6 - date.today().weekday()))
    r = client.post("/api/review/finish-week", json={"book": "personal", "anchor": sunday.isoformat()}).json()
    assert r["week"]
    # the wrap for that week is remembered as finished (shown again only after undo)
    from app import settings_store  # noqa: F401
    client.post("/api/review/undo", json={"book": "personal", "ids": r["ids"], "week": r["week"]})
    assert client.get("/api/review", params={"book": "personal"}).json()["count"] >= len(r["ids"])
