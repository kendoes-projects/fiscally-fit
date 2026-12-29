import json
import logging
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import config, security, settings_store, simplefin
from .access import owner
from .models import Account, BalanceSnapshot, Transaction
from .move_house import settle_moved
from .rules import clean_payee

log = logging.getLogger(__name__)

ACCESS_KEY = "simplefin_access_url"


def _from_ts(ts) -> date | None:
    if ts in (None, "", 0):
        return None
    return datetime.fromtimestamp(int(ts), tz=UTC).date()


def save_access_url(db: Session, access_url: str) -> None:
    settings_store.put(db, ACCESS_KEY, security.encrypt(access_url))
    db.commit()


def get_access_url(db: Session) -> str | None:
    token = settings_store.get(db, ACCESS_KEY)
    return security.decrypt(token) if token else None


def snapshot(db: Session, account: Account, day: date, balance: Decimal) -> None:
    snap = db.scalar(select(BalanceSnapshot).where(BalanceSnapshot.account_id == account.id,
                                                   BalanceSnapshot.date == day))
    if snap:
        snap.balance = balance
    else:
        db.add(BalanceSnapshot(account_id=account.id, date=day, balance=balance))


def import_account_set(db: Session, data: dict, window_start: date) -> dict:
    """Apply one SimpleFIN Account Set to the database. Returns counts."""
    conns = {c.get("conn_id"): c.get("name") for c in data.get("connections", []) or []}
    new_txs: list[Transaction] = []
    replaced: list[tuple[int, Transaction]] = []  # pending row id -> the posted row that replaced it
    counts = {"accounts": 0, "new_accounts": 0, "new": 0, "updated": 0, "removed_pending": 0}
    today = date.today()

    for a in data.get("accounts", []) or []:
        counts["accounts"] += 1
        acct = db.scalar(select(Account).where(Account.simplefin_id == a["id"]))
        if not acct:
            acct = Account(simplefin_id=a["id"], name=a.get("name") or "Account", book=None, owner_id=owner())
            db.add(acct)
            counts["new_accounts"] += 1
        acct.name = a.get("name") or acct.name
        acct.institution = conns.get(a.get("conn_id")) or (a.get("org") or {}).get("name") or acct.institution
        acct.currency = a.get("currency") or "USD"
        acct.balance = Decimal(str(a.get("balance", "0")))
        avail = a.get("available-balance")
        acct.available_balance = Decimal(str(avail)) if avail not in (None, "") else None
        acct.balance_date = _from_ts(a.get("balance-date")) or today
        db.flush()
        snapshot(db, acct, acct.balance_date, acct.balance)
        if a.get("holdings") is not None:
            from .holdings import from_simplefin
            from_simplefin(db, acct, a["holdings"])
        if acct.hidden:  # hidden (e.g. switched to Plaid): keep the balance, skip the charges so nothing doubles up
            continue

        incoming = a.get("transactions", []) or []
        incoming_ids = {t["id"] for t in incoming}
        existing = {t.simplefin_id: t for t in db.scalars(
            select(Transaction).where(Transaction.account_id == acct.id, Transaction.simplefin_id.in_(incoming_ids))
        )} if incoming_ids else {}
        stale_pending = list(db.scalars(select(Transaction).where(
            Transaction.account_id == acct.id, Transaction.pending.is_(True), Transaction.source == "simplefin",
            Transaction.posted >= window_start - timedelta(days=7),
        )))
        stale_pending = [t for t in stale_pending if t.simplefin_id not in incoming_ids]

        for t in incoming:
            posted = _from_ts(t.get("posted")) or _from_ts(t.get("transacted_at")) or today
            amount = Decimal(str(t.get("amount", "0")))
            pending = bool(t.get("pending")) or not t.get("posted")
            desc = (t.get("description") or "").strip()
            tx = existing.get(t["id"])
            if tx:
                tx.posted, tx.amount, tx.pending, tx.description = posted, amount, pending, desc
                if not tx.payee:
                    tx.payee = clean_payee(desc)
                counts["updated"] += 1
                continue
            tx = Transaction(account_id=acct.id, simplefin_id=t["id"], posted=posted, amount=amount,
                             description=desc, payee=clean_payee(desc), pending=pending, source="simplefin")
            tx.account = acct
            # A posted transaction often replaces a pending one with a new id: carry the user's edits over.
            if not pending:
                for old in stale_pending:
                    if old.amount == amount and abs((old.posted - posted).days) <= 5:
                        tx.category_id, tx.category_manual = old.category_id, old.category_manual
                        tx.cat_source, tx.cat_confidence = old.cat_source, old.cat_confidence
                        tx.notes, tx.split, tx.split_a_pct, tx.contributor = old.notes, old.split, old.split_a_pct, old.contributor
                        tx.reviewed = old.reviewed if old.reviewed is not None else True
                        tx.for_month = old.for_month
                        if old.moved_to:  # it was moved to House while pending: keep it there
                            tx.moved_to, tx.duplicate_of = old.moved_to, old.duplicate_of
                        replaced.append((old.id, tx))
                        stale_pending.remove(old)
                        db.delete(old)
                        counts["removed_pending"] += 1
                        break
            if tx.reviewed is None:
                tx.reviewed = False
            db.add(tx)
            new_txs.append(tx)
            counts["new"] += 1

        for old in stale_pending:  # pending charges that vanished (cancelled or re-issued)
            db.delete(old)
            counts["removed_pending"] += 1

    db.flush()
    # anything hidden as a copy of a pending charge now points at the posted one
    for old_id, tx in replaced:
        for t in db.scalars(select(Transaction).where(Transaction.duplicate_of == old_id)):
            t.duplicate_of = tx.id
    # the bank wins over a CSV import: keep this row, bring over the category etc. you had on the CSV copy, hide the copy
    from .duplicates import absorb, csv_twin
    taken: set[int] = set()
    counts["replaced_csv"] = 0
    for tx in new_txs:
        if tx.duplicate_of or tx.moved_to:
            continue
        twin = csv_twin(db, tx, taken)
        if twin is not None:
            taken.add(twin.id)
            absorb(db, tx, twin)
            counts["replaced_csv"] += 1
    db.flush()
    from .autocat import auto_categorize
    counts["categorized"] = auto_categorize(db, [t for t in new_txs if not t.category_manual and t.category_id is None])
    try:  # card payments / transfers between your own accounts aren't spending
        from .transfers import detect
        counts["transfers"] = detect(db, ids=[t.id for t in new_txs if not t.duplicate_of])["filed"]
    except Exception:
        log.exception("Finding transfers failed")
    try:  # "always move to House" rules
        from .quick_rules import house_moves
        counts["moved_house"] = house_moves(db, [t for t in new_txs if not t.duplicate_of])
    except Exception:
        log.exception("Moving to House by rule failed")
    counts["new_ids"] = [t.id for t in new_txs]
    return counts


def _relink_receipts(db: Session, counts: dict) -> None:
    """Receipts scanned before their charge posted get linked now that it has."""
    try:
        from .receipts import recheck
        r = recheck(db)
        counts["receipts_linked"] = r["linked"] + r["moved"]
    except Exception:  # noqa: BLE001
        db.rollback()
        log.exception("Receipt recheck after sync failed")


def run_sync(db: Session, start: date | None = None, client=None) -> dict:
    access = get_access_url(db)
    if not access:
        raise simplefin.SimpleFINError("SimpleFIN isn't connected yet.")
    last = settings_store.get(db, "last_sync_at")
    if start is None:
        if last:
            start = datetime.fromisoformat(last).date() - timedelta(days=config.SYNC_OVERLAP_DAYS)
        else:
            start = date.today() - timedelta(days=config.INITIAL_SYNC_DAYS)
    try:
        data = simplefin.fetch_accounts(access, start=start, pending=True, client=client)
        counts = import_account_set(db, data, start)
        errors = [e if isinstance(e, str) else (e.get("msg") or str(e))
                  for e in (data.get("errlist") or data.get("errors") or [])]
        settings_store.put(db, "last_sync_at", datetime.now(UTC).isoformat())
        new_ids = counts.pop("new_ids", [])
        settings_store.put(db, "last_sync_status", json.dumps({"ok": True, "counts": counts, "errors": errors}))
        db.commit()
        settle_moved(db)
        _relink_receipts(db, counts)
        _notify(db, new_ids, True)
        return {"ok": True, "counts": counts, "errors": errors}
    except Exception as exc:
        db.rollback()
        settings_store.put(db, "last_sync_status", json.dumps({"ok": False, "error": str(exc)}))
        settings_store.put(db, "last_sync_attempt_at", datetime.now(UTC).isoformat())
        db.commit()
        _notify(db, [], False, str(exc))
        raise


def _notify(db: Session, new_ids: list[int], ok: bool, error: str | None = None) -> None:
    """Notifications must never break a sync."""
    try:
        from .notify import after_sync
        after_sync(db, new_ids, ok, error)
    except Exception:  # noqa: BLE001
        db.rollback()
