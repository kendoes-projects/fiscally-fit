"""Holdings from the bank sync drive the split by kind of investment and the top holdings table."""
from datetime import date
from decimal import Decimal

from sqlalchemy import delete

from app import growth, holdings, sync
from app.models import Account, BalanceSnapshot, Holding


def test_classify():
    assert holdings.classify("etf", "Vanguard Total Stock Market ETF") == "stocks"
    assert holdings.classify("etf", "Vanguard Total Bond Market ETF") == "bonds"
    assert holdings.classify("mutual fund", "Fidelity Government Money Market", cash=False) == "cash"
    assert holdings.classify("cryptocurrency", "Bitcoin") == "crypto"
    assert holdings.classify(None, "XYZ Corp") == "unset"      # no type and no clue: Unknown, not stocks


def test_simplefin_and_plaid_holdings_feed_growth(as_alex, ids):
    db = as_alex
    a = Account(name="Hold IRA", type="investment", book="personal", owner_id=ids["alex"], hidden=False,
                simplefin_id="hold-ira", balance=Decimal("1000"), tax_type="roth_ira", asset_class="stocks")
    db.add(a)
    db.commit()
    try:
        data = {"accounts": [{"id": "hold-ira", "name": "Hold IRA", "balance": "1000", "transactions": [], "holdings": [
            {"id": "h1", "symbol": "VTI", "description": "Vanguard Total Stock Market ETF", "shares": "3",
             "market_value": "750", "cost_basis": "600"},
            {"id": "h2", "symbol": "BND", "description": "Vanguard Total Bond Market ETF", "shares": "3",
             "market_value": "250", "cost_basis": "260"}]}]}
        sync.import_account_set(db, data, date.today())
        db.add(BalanceSnapshot(account_id=a.id, date=date(2025, 1, 1), balance=Decimal("900")))
        db.commit()
        rep = growth.report(db, "all")
        mine = next(r for r in rep["accounts"] if r["id"] == a.id)
        assert "Stocks & stock funds 75%" in mine["holds"] and "Bonds & bond funds 25%" in mine["holds"]
        top = [h for h in rep["holdings"] if h["account"] == "Hold IRA"]
        assert top[0]["symbol"] == "VTI" and top[0]["gain"] == 150.0

        # Plaid replaces them on its sync
        n = holdings.from_plaid(db, {"securities": [{"security_id": "s1", "ticker_symbol": "BTC", "name": "Bitcoin",
                                                     "type": "cryptocurrency"}],
                                     "holdings": [{"account_id": "p1", "security_id": "s1", "quantity": 0.01,
                                                   "institution_value": 1000, "cost_basis": None}]}, {"p1": a})
        db.commit()
        assert n == 1 and holdings.mixes(db, [a]) == {a.id: {"crypto": 1.0}}
    finally:
        db.rollback()
        for model in (Holding, BalanceSnapshot):
            db.execute(delete(model).where(model.account_id == a.id))
        db.execute(delete(Account).where(Account.id == a.id))
        db.commit()


def test_saving_rate_against_goal(client):
    r = client.get("/api/wealth/retirement").json()
    assert r["prefs"]["saving_goal_pct"] == 15.0 and "saving_pct" in r
    assert client.put("/api/wealth/prefs", json={"saving_goal_pct": 140}).status_code == 400
