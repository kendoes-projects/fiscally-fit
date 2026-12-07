"""Settings → Start fresh: erase a whole Personal history, for one person only."""
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select

from app.models import Account, BalanceSnapshot, Transaction, User
from app.security import hash_password
from tests.conftest import PASSWORD, _client


def test_start_fresh_erases_only_my_personal_history(app, db, ids):
    # a third person with their own history, so the demo household's data is left alone for other tests
    pat = User(username="pat-erase", display_name="Pat", password_hash=hash_password(PASSWORD), is_admin=False)
    db.add(pat)
    db.flush()
    a = Account(name="Pat checking", type="checking", book="personal", owner_id=pat.id, is_manual=True, hidden=False,
                balance=Decimal("50"))
    db.add(a)
    db.flush()
    db.add_all([Transaction(account_id=a.id, posted=date(2026, 1, d), amount=Decimal("-5"), payee="Cafe",
                            description="Cafe", source="manual") for d in (3, 4, 5)])
    db.add(BalanceSnapshot(account_id=a.id, date=date(2026, 1, 31), balance=Decimal("50")))
    db.commit()
    aid = a.id
    others = db.scalar(select(func.count(Transaction.id)).where(Transaction.account_id != aid))

    pat_client = _client(app, "pat-erase")
    s = pat_client.get("/api/me/history").json()
    assert s["transactions"] == 3 and s["values"] == 1 and s["unconnected_accounts"] == 1
    assert pat_client.post("/api/me/history/erase", json={"confirm": "erase", "password": PASSWORD}).status_code == 400
    assert pat_client.post("/api/me/history/erase", json={"confirm": "ERASE", "password": "wrong"}).status_code == 403
    r = pat_client.post("/api/me/history/erase", json={"confirm": "ERASE", "password": PASSWORD, "remove_accounts": True})
    assert r.status_code == 200 and r.json()["transactions"] == 3 and r.json()["accounts_removed"] == 1

    db.expire_all()
    assert db.get(Account, aid) is None
    assert not db.scalars(select(BalanceSnapshot).where(BalanceSnapshot.account_id == aid)).all()
    assert db.scalar(select(func.count(Transaction.id))) == others   # Alex's and Sam's history untouched
