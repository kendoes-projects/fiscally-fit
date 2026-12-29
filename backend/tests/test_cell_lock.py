"""A House spreadsheet cell locked to "use my own amount": bank charges stop counting, the typed amount does."""
from datetime import date

from app.stats import add_months


def test_lock_keeps_my_amount_and_unlock_restores_the_bank(client):
    m = add_months(date.today().replace(day=1), -2)
    g = client.get("/api/house/grid", params={"year": m.year}).json()
    row = next(r for r in g["rows"] if r["kind"] == "bill" and r["months"][m.month - 1]
               and r["months"][m.month - 1]["synced"] > 0)
    bank = row["months"][m.month - 1]["total"]
    body = {"year": m.year, "month": m.month, "category_id": row["category_id"], "split": row["split"]}
    before = client.get("/api/house/month", params={"year": m.year, "month": m.month}).json()["total"]

    g = client.put("/api/house/grid/lock", json={**body, "locked": True}).json()
    cell = next(r for r in g["rows"] if r["key"] == row["key"])["months"][m.month - 1]
    assert cell["locked"] and cell["total"] == bank and cell["synced"] == 0     # same number, now all typed

    g = client.put("/api/house/grid/cell", json={**body, "amount": "10"}).json()    # type a new amount
    assert next(r for r in g["rows"] if r["key"] == row["key"])["months"][m.month - 1]["total"] == 10
    month = client.get("/api/house/month", params={"year": m.year, "month": m.month}).json()
    assert round(month["total"] - before, 2) == round(10 - bank, 2)                # House totals follow the lock
    detail = client.get("/api/house/grid/cell", params={"year": m.year, "month": m.month, "key": row["key"]}).json()
    assert detail["locked"] and detail["total"] == 10 and any(i["not_counted"] for i in detail["transactions"])

    g = client.put("/api/house/grid/lock", json={**body, "locked": False}).json()
    cell = next(r for r in g["rows"] if r["key"] == row["key"])["months"][m.month - 1]
    assert not cell["locked"] and cell["total"] == bank and cell["manual"] == 0     # back to the bank charges only
