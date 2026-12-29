"""Every House number comes from the same charges: the spreadsheet, settle-up, dashboard, budgets, cash flow and forecast
agree on which month a bill is for, on cells locked to "use my own amount", and on purchases the bank still has pending."""
from datetime import date, timedelta
from decimal import Decimal as D

import pytest
from sqlalchemy import select

from app import budgets, cashcal, duplicates, forecast, grid, house, move_house, recurring, review, stats
from app.models import Account, Budget, Category, RecurringOverride, Transaction

Y = 2023  # a year the demo data doesn't touch
JUN, JUL = date(Y, 6, 1), date(Y, 7, 1)


@pytest.fixture
def home(as_alex):
    db = as_alex
    joint = db.scalar(select(Account).where(Account.simplefin_id == "demo-joint"))
    cats = {c.name: c for c in db.scalars(select(Category).where(Category.book == "house"))}
    made = []

    def add(day, amount, cat, payee="Someone", **kw):
        t = Transaction(account_id=joint.id, posted=day, amount=D(str(amount)), description=payee.upper(), payee=payee,
                        category_id=cats[cat].id if cat else None, source=kw.pop("source", "plaid"), pending=kw.pop("pending", False), **kw)
        db.add(t)
        db.commit()
        made.append(t.id)
        return t
    yield db, cats, add
    db.rollback()
    for t in db.scalars(select(Transaction).where(Transaction.id.in_(made) | Transaction.parent_id.in_(made))):
        db.delete(t)
    cats["Rent"].early_days = None
    db.execute(grid.CellLock.__table__.delete())
    db.execute(Transaction.__table__.delete().where(Transaction.source == "grid", Transaction.posted < date(Y + 1, 1, 1)))
    db.commit()


def _june(db):
    return next(r for r in grid.get_grid(db, Y)["summary"][5:6])["total"]


def test_a_pending_purchase_counts_right_away(home):
    db, cats, add = home
    add(date(Y, 6, 20), -40, "House supplies", pending=True)
    row = next(r for r in grid.get_grid(db, Y)["rows"] if r["label"] == "House supplies")
    assert row["months"][5]["total"] == 40
    assert house.month_summary(db, Y, 6)["total"] == 40
    assert stats.summarize(db, "house", JUN, JUL)["spending"] == 40


def test_every_house_total_agrees(home):
    db, cats, add = home
    cats["Rent"].early_days = 5
    db.commit()
    add(date(Y, 7, 1), -1000, "Rent")                      # paid July 1: June's rent
    add(date(Y, 6, 12), -90, "Electric")
    add(date(Y, 6, 25), -30, "Food", pending=True)
    grid.lock_cell(db, Y, 6, cats["Electric"].id, "shared", None, True)
    grid.set_cell(db, Y, 6, cats["Electric"].id, "shared", None, D("75"))  # my own amount: the bank's 90 stops counting
    want = 1000 + 75 + 30
    assert _june(db) == want
    assert house.year_table(db, Y)["month_totals"][5] == want
    assert house.year_table(db, Y)["total"] == want
    s = stats.summarize(db, "house", JUN, JUL)
    assert s["spending"] == want and {c["name"]: c["amount"] for c in s["by_category"]}["Rent"] == 1000
    assert stats.summarize(db, "house", JUL, date(Y, 8, 1))["spending"] == 0
    assert [p["spending"] for p in stats.series(db, "house", "month", 2, JUL)] == [want, 0]
    assert review.cashflow(db, "house", JUN, JUL)["spending"] == want
    cats_by_month, *_ = forecast._history(db, "house", date(Y, 1, 1), date(Y + 1, 1, 1))
    assert cats_by_month["Rent"] == {(Y, 6): 1000.0} and cats_by_month["Electric"] == {(Y, 6): 75.0}
    b = Budget(book="house", category_id=cats["Rent"].id, amount=D(1200), warn_pct=80)
    assert budgets.spent_in(db, b, JUN, JUL)[0] == 1000 and budgets.spent_in(db, b, JUL, date(Y, 8, 1))[0] == 0


def test_same_point_last_month_compares_like_with_like(home):
    db, cats, add = home
    cats["Rent"].early_days = 5
    db.commit()
    add(date(Y, 7, 1), -1000, "Rent")   # June's rent, but paid after June ended
    add(date(Y, 6, 3), -50, "Food")
    assert stats.summarize(db, "house", JUN, JUL, until=date(Y, 6, 30))["spending"] == 50


def test_nobody_without_house_access_gets_house_numbers(ids, home):
    from app.access import HOUSE
    db, cats, add = home
    add(date(Y, 6, 12), -90, "Electric")
    token = HOUSE.set(False)
    try:
        assert stats.book_transactions(db, "house", JUN, JUL) == []
    finally:
        HOUSE.reset(token)


def test_moved_while_pending_settles_with_the_original(home):
    db, cats, add = home
    card = db.scalar(select(Account).where(Account.simplefin_id == "demo-card"))
    t = Transaction(account_id=card.id, posted=date(Y, 6, 9), amount=D("-20"), description="CAFE", payee="Cafe", source="plaid", pending=True)
    gone = Transaction(account_id=card.id, posted=date(Y, 6, 9), amount=D("-7"), description="HOLD", payee="Hold", source="plaid", pending=True)
    db.add_all([t, gone])
    db.commit()
    move_house.move(db, [t.id, gone.id], "", "shared", cats["Food"].id)
    copy, hold = t.moved_to, gone.moved_to
    t.pending, t.amount, t.posted = False, D("-24"), date(Y, 6, 10)  # it posted, with the tip
    db.delete(gone)                                                  # the bank dropped this one
    db.commit()
    move_house.settle_moved(db)
    db.expire_all()
    c = db.get(Transaction, copy)
    assert (c.pending, c.amount, c.posted) == (False, D("-24"), date(Y, 6, 10))
    assert db.get(Transaction, hold) is None
    db.delete(c)
    db.delete(t)
    db.commit()


def test_a_locked_cell_is_not_a_duplicate(home):
    db, cats, add = home
    bank = add(date(Y, 6, 12), -90, "Electric")
    assert not any(bank.id in (d["a"]["id"], d["b"]["id"]) for d in duplicates.find_duplicates(db, "house"))
    grid.lock_cell(db, Y, 6, cats["Electric"].id, "shared", None, True)  # typed 90 + an uncounted bank 90
    assert not any(bank.id in (d["a"]["id"], d["b"]["id"]) for d in duplicates.find_duplicates(db, "house"))


def test_rent_is_one_monthly_bill_however_the_bank_spells_it(home):
    db, cats, add = home
    today = date(Y, 12, 29)
    everyday = cashcal.build(db, "house", today=today)["daily_spending"]
    names = ["Oak Realty & Management Inc", "Oak Realty and Management"]
    for i, m in enumerate((8, 9, 10, 11, 12)):
        t = add(date(Y, m, 1), -2050, "Rent", payee=names[i % 2])
        t.has_parts = True   # split into rent + water: the bank still takes one payment
        for amt, c in ((-2000, "Rent"), (-50, "Water")):
            db.add(Transaction(account_id=t.account_id, posted=t.posted, amount=D(amt), description=t.description, payee=t.payee,
                               category_id=cats[c].id, source="split", parent_id=t.id))
    db.commit()
    found = [r for r in recurring.detect(db, "house", today) if "oak" in r["key"]]
    assert [(r["frequency"], r["amount"], r["next_due"]) for r in found] == [("monthly", 2050.0, f"{Y + 1}-01-01")]
    cash = cashcal.build(db, "house", today=today)  # the cash forecast expects the rent, and doesn't also call it everyday spending
    assert (f"{Y + 1}-01-01", -2050.0) in {(e["date"], e["amount"]) for e in cash["events"]} and cash["daily_spending"] == everyday
    # a name you gave the bill before the spellings were merged still applies
    ov = RecurringOverride(key="house|oak realty management inc", name="Our rent", owner_id=None)
    db.add(ov)
    db.commit()
    assert [r["name"] for r in recurring.detect(db, "house", today) if "oak" in r["key"]] == ["Our rent"]
    db.delete(ov)
    db.commit()


def test_cash_flow_matches_the_dashboard_when_a_category_nets_a_refund(as_alex, ids):
    db = as_alex
    chk = db.scalar(select(Account).where(Account.simplefin_id == "demo-chk"))
    cat = {c.name: c for c in db.scalars(select(Category).where(Category.book == "personal", Category.owner_id == ids["alex"]))}
    rows = [Transaction(account_id=chk.id, posted=JUN + timedelta(days=i), amount=D(a), description=n, payee=n, category_id=cat[n].id, source="plaid")
            for i, (n, a) in enumerate((("Paycheck", 1000), ("Shopping", -300), ("Insurance", 120)))]
    db.add_all(rows)
    db.commit()
    s, c = stats.summarize(db, "personal", JUN, JUL), review.cashflow(db, "personal", JUN, JUL)
    assert (c["income"], c["spending"], c["savings_rate"]) == (s["income"], s["spending"], s["savings_rate"]) == (1000, 180, 82.0)
    hub = next(i for i, n in enumerate(c["nodes"]) if n["kind"] == "hub")
    assert sum(ln["value"] for ln in c["links"] if ln["target"] == hub) == sum(ln["value"] for ln in c["links"] if ln["source"] == hub)
    for t in rows:
        db.delete(t)
    db.commit()


def test_net_worth_chart_ends_at_the_total(as_alex, ids):
    db = as_alex
    a = Account(name="Never synced", type="savings", book="personal", owner_id=ids["alex"], balance=D("37.54"), is_manual=True)  # no snapshot
    db.add(a)
    db.commit()
    nw = stats.net_worth(db)
    assert nw["series"][-1]["value"] == nw["total"]
    db.delete(a)
    db.commit()


def test_typing_what_someone_put_in_shows_exactly_that(home):
    db, cats, add = home
    give = cats["Contributions"].id
    add(date(Y, 6, 2), 500, "Contributions", contributor="a")
    add(date(Y, 6, 3), -40, "Contributions", contributor="a")  # sent back: not in the cell, so not in the sum either
    grid.set_cell(db, Y, 6, give, "shared", "a", D("700"))
    row = next(r for r in grid.get_grid(db, Y)["rows"] if r["key"] == f"contribution:{give}:shared:a")
    assert row["months"][5]["total"] == 700


def test_a_bad_cell_key_is_just_empty(client):
    r = client.get("/api/house/grid/cell", params={"year": Y, "month": 6, "key": "nonsense"})
    assert r.status_code == 200 and r.json()["transactions"] == []
