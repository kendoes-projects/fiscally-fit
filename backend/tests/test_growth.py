from datetime import date
from decimal import Decimal

import pytest

from app import growth
from app.models import Account, BalanceSnapshot, InvestmentFlow

_made: list[int] = []


@pytest.fixture(autouse=True)
def _cleanup(db):
    """These accounts are only for this file: remove them so other tests see the demo household unchanged."""
    yield
    from sqlalchemy import delete
    db.rollback()
    for aid in _made:
        db.execute(delete(BalanceSnapshot).where(BalanceSnapshot.account_id == aid))
        db.execute(delete(InvestmentFlow).where(InvestmentFlow.account_id == aid))
        db.execute(delete(Account).where(Account.id == aid))
    db.commit()
    _made.clear()


def _acct(db, label, snaps, flows=(), **kw):
    a = Account(name=label, type="investment", book="personal", owner_id=kw.pop("owner_id"), hidden=False,
                is_manual=True, balance=Decimal(snaps[-1][1]), **kw)
    db.add(a)
    db.flush()
    _made.append(a.id)
    for d, b in snaps:
        db.add(BalanceSnapshot(account_id=a.id, date=d, balance=Decimal(b)))
    for d, v in flows:
        db.add(InvestmentFlow(account_id=a.id, date=d, amount=Decimal(v)))
    db.commit()
    return a


def test_simple_year_no_deposits(db, ids, as_alex):
    _acct(db, "Index fund", [(date(2024, 12, 31), 10000), (date(2025, 12, 31), 11000)],
          asset_class="stocks", owner_id=ids["alex"])
    r = growth.report(db, "custom", "2025-01-01", "2025-12-31", today=date(2026, 1, 15))
    row = next(a for a in r["accounts"] if a["name"] == "Index fund")
    assert row["gain"] == 1000 and row["return_pct"] == 10.0 and row["put_in"] == 0


def test_deposits_are_not_growth_and_are_time_weighted(db, ids, as_alex):
    # 10,000 at the start, 2,000 added half way, worth 13,000 at the end: gain 1,000 on ~11,000 invested on average
    _acct(db, "Brokerage X", [(date(2024, 12, 31), 10000), (date(2025, 12, 31), 13000)],
          flows=[(date(2025, 7, 2), 2000)], asset_class="mix", asset_mix='{"stocks": 60, "bonds": 40}',
          owner_id=ids["alex"])
    r = growth.report(db, "custom", "2025-01-01", "2025-12-31", today=date(2026, 1, 15))
    row = next(a for a in r["accounts"] if a["name"] == "Brokerage X")
    assert row["gain"] == 1000 and row["put_in"] == 2000
    assert 9.0 < row["return_pct"] < 9.1          # 1000 / (10000 + 2000 * 182/365)
    assert row["growth_share_pct"] == round(1000 / 12000 * 100, 2)
    assert "Bonds & bond funds 40%" in row["holds"]   # 40% of the account counts as bonds
    acct = db.get(Account, row["id"])
    assert growth.mix(acct) == {"stocks": 0.6, "bonds": 0.4}


def test_ten_years_from_imported_history_is_annualized(db, ids, as_alex):
    _acct(db, "Old IRA", [(date(2015, 12, 31), 1000)], tax_type="roth_ira", owner_id=ids["alex"])
    text = "account,date,balance,contributed\nOld IRA,2025-12-31,2593.74,\n"
    out = growth.import_history(db, text + "Nobody,2020-01-01,5,\n")
    assert out["balances"] == 1 and out["unknown_accounts"] == ["Nobody"]
    r = growth.report(db, "custom", "2016-01-01", "2025-12-31", today=date(2026, 1, 15))
    row = next(a for a in r["accounts"] if a["name"] == "Old IRA")
    assert row["kind"].startswith("Retirement")
    assert abs(row["annual_pct"] - 10.0) < 0.05   # 1000 -> 2593.74 over 10 years is 10% a year
    assert len([y for y in r["years"] if y["year"] >= 2016]) == 10


def test_api(client):
    r = client.get("/api/wealth/growth", params={"period": "all"})
    assert r.status_code == 200 and "by_asset" in r.json()
    assert client.get("/api/wealth/growth", params={"period": "nope"}).status_code == 400
    assert client.get("/api/wealth/growth/history-template.csv").text.startswith("account,date,balance")


def test_demo_household_has_years_of_growth(client):
    r = client.get("/api/wealth/growth", params={"period": "10y"}).json()
    assert r["total"]["put_in"] > 0 and r["total"]["annual_pct"] is not None
    assert {x["key"] for x in r["by_asset"]} >= {"stocks", "bonds", "crypto"}
    assert {x["key"] for x in r["by_kind"]} >= {"retirement", "taxable", "crypto"}
    assert len(r["years"]) >= 8
