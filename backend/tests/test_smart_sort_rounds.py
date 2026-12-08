"""Smart sort works through everything in rounds: the count isn't capped and each round picks up where the last left."""
from datetime import date
from decimal import Decimal

from sqlalchemy import delete, select

from app import ai
from app.models import Account, Transaction


def test_rounds_cover_every_transaction_once(db, as_alex, ids, monkeypatch):
    acct = db.scalar(select(Account).where(Account.owner_id == ids["alex"], Account.type == "checking"))
    made = [Transaction(account_id=acct.id, posted=date(2026, 1, 2 + i), amount=Decimal("-3"), payee=f"Round test {i}",
                        description=f"Round test {i}", source="manual") for i in range(5)]
    db.add_all(made)
    db.commit()
    total = ai.deep_sort_count(db, "personal", "unsure")
    assert total >= 5
    monkeypatch.setattr(ai, "DEEP_MAX", 2)
    seen = []
    for offset in range(0, total, 2):
        seen += [t.id for t in ai.deep_sort_targets(db, "personal", "unsure", offset)]
    assert len(seen) == total and len(set(seen)) == total   # nothing skipped, nothing twice
    assert ai.deep_sort_count(db, "personal", "unsure") == total  # the count isn't limited by the round size
    db.execute(delete(Transaction).where(Transaction.id.in_([t.id for t in made])))
    db.commit()


def test_count_endpoint_reports_round_size(client):
    r = client.get("/api/ai/deep-sort/count", params={"book": "personal"}).json()
    assert r["per_round"] == ai.DEEP_MAX and r["uncategorized"] >= 0
