"""Plaid: a second way to bring in bank data, next to SimpleFIN.

Flow
  1. The admin saves Plaid's client_id + secret (Settings -> Plaid). The secret is encrypted with APP_SECRET.
  2. Someone clicks "Connect a bank": we make a link token, the browser opens Plaid Link (a popup; banks that use
     OAuth open their own site in a popup on desktop - no redirect URI needed), and Link hands back a public token.
  3. We swap it for an access token (encrypted, never sent to the browser) and pull the accounts and up to two
     years of transactions with /transactions/sync, then keep syncing daily alongside SimpleFIN.

How Plaid data lands in Fiscally Fit
  * Accounts use simplefin_id = "plaid:<account_id>" (same column, so everything that keys on it keeps working).
    New accounts start unassigned (Personal / House picked on Accounts), like SimpleFIN ones.
  * Transactions: source "plaid", simplefin_id = "plaid:<transaction_id>". Plaid amounts are positive for money out,
    so the sign is flipped. A posted charge replacing a pending one carries your edits over.
  * Balances: card and loan balances are stored as negative (what you owe), like SimpleFIN.
  * Liabilities (if the bank supports it): APR, minimum payment and original loan amount fill the account fields
    used by Principal vs interest and the payoff estimates.
  * If an account is already coming in through SimpleFIN (same last 4 digits), the Plaid copy starts hidden so
    nothing is counted twice. "Switch to Plaid" moves the history across and hides the SimpleFIN copy instead.

Plaid's free Trial plan allows 10 Items (bank logins) ever - removing one doesn't give the slot back."""
import logging
import re
from datetime import UTC, date, datetime
from decimal import Decimal

import httpx
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import security, settings_store
from .access import owner
from .models import Account, BalanceSnapshot, PlaidItem, Transaction

log = logging.getLogger(__name__)

HOSTS = {"production": "https://production.plaid.com", "sandbox": "https://sandbox.plaid.com"}
NEEDS_LOGIN = {"ITEM_LOGIN_REQUIRED", "PENDING_EXPIRATION", "PENDING_DISCONNECT", "INVALID_UPDATED_USERNAME",
               "INSUFFICIENT_CREDENTIALS", "USER_SETUP_REQUIRED", "MFA_NOT_SUPPORTED", "NO_ACCOUNTS"}
TRIAL_LIMIT = 10


def _client() -> httpx.Client:
    return httpx.Client(timeout=60)


class PlaidError(Exception):
    def __init__(self, msg: str, code: str | None = None):
        super().__init__(msg)
        self.code = code


# ---------- settings ----------

def config(db: Session) -> dict:
    enc = settings_store.get(db, "plaid_secret")
    return {"client_id": settings_store.get(db, "plaid_client_id") or "", "secret": security.decrypt(enc) if enc else "",
            "env": settings_store.get(db, "plaid_env") or "production",
            "created": int(settings_store.get(db, "plaid_items_created") or 0)}


def public_config(db: Session) -> dict:
    c = config(db)
    return {"configured": bool(c["client_id"] and c["secret"]), "client_id": c["client_id"],
            "secret_saved": bool(c["secret"]), "env": c["env"], "items_created": c["created"], "trial_limit": TRIAL_LIMIT,
            "key_error": bool(settings_store.get(db, "plaid_secret")) and not c["secret"]}


def save_config(db: Session, client_id: str | None, secret: str | None, env: str | None) -> dict:
    if client_id is not None:
        settings_store.put(db, "plaid_client_id", client_id.strip())
    if secret:
        settings_store.put(db, "plaid_secret", security.encrypt(secret.strip()))
    if env in HOSTS:
        settings_store.put(db, "plaid_env", env)
    db.commit()
    return public_config(db)


def _call(db: Session, path: str, body: dict, client: httpx.Client | None = None) -> dict:
    c = config(db)
    if not (c["client_id"] and c["secret"]):
        raise PlaidError("Plaid isn't set up yet. An admin adds the Plaid client ID and secret in Settings → Plaid.")
    payload = {"client_id": c["client_id"], "secret": c["secret"], **body}
    try:
        resp = (client or _client()).post(HOSTS[c["env"]] + path, json=payload)
    except httpx.HTTPError as exc:
        raise PlaidError(f"Couldn't reach Plaid: {exc}") from exc
    try:
        data = resp.json()
    except ValueError:
        raise PlaidError(f"Plaid answered {resp.status_code} with something unreadable") from None
    if resp.status_code >= 400 or data.get("error_code"):
        code = data.get("error_code")
        msg = data.get("display_message") or data.get("error_message") or f"Plaid error {resp.status_code}"
        raise PlaidError(f"{msg} ({code})" if code else msg, code)
    return data


def check_keys(db: Session, client=None) -> str:
    """A cheap call that proves the keys work: Plaid's institutions list (1 result)."""
    _call(db, "/institutions/get", {"count": 1, "offset": 0, "country_codes": ["US"]}, client)
    return "Plaid keys work."


# ---------- connecting ----------

def link_token(db: Session, item: PlaidItem | None = None, client=None) -> str:
    body = {"client_name": "Fiscally Fit", "language": "en", "country_codes": ["US"],
            "user": {"client_user_id": f"ledger-user-{owner()}"}}
    if item is not None:  # update mode: log back in to a bank that needs it
        body["access_token"] = _token(item)
    else:
        c = config(db)
        if c["env"] == "production" and c["created"] >= TRIAL_LIMIT:
            raise PlaidError(f"All {TRIAL_LIMIT} free Plaid connections have been used. Plaid's Trial plan doesn't "
                             "give slots back when a bank is removed.")
        body.update({"products": ["transactions"], "optional_products": ["liabilities", "investments"],
                     "transactions": {"days_requested": 730}})
    return _call(db, "/link/token/create", body, client)["link_token"]


def _token(item: PlaidItem) -> str:
    tok = security.decrypt(item.access_token)
    if not tok:
        raise PlaidError("This bank's Plaid token can't be read (APP_SECRET changed?). Reconnect the bank.")
    return tok


def connect(db: Session, public_token: str, institution: dict | None = None, client=None) -> dict:
    r = _call(db, "/item/public_token/exchange", {"public_token": public_token}, client)
    item = db.scalar(select(PlaidItem).where(PlaidItem.item_id == r["item_id"]))
    if item is None:
        item = PlaidItem(owner_id=owner(), item_id=r["item_id"], access_token=security.encrypt(r["access_token"]))
        db.add(item)
        settings_store.put(db, "plaid_items_created", str(config(db)["created"] + 1))
    else:
        item.access_token = security.encrypt(r["access_token"])
    inst = institution or {}
    item.institution_id = inst.get("institution_id") or inst.get("id") or item.institution_id
    item.institution = inst.get("name") or item.institution
    item.status, item.error = "ok", None
    db.commit()
    result = sync_item(db, item, client)
    return {"item": item_json(db, item), "sync": result}


def reconnected(db: Session, item: PlaidItem, client=None) -> dict:
    item.status, item.error = "ok", None
    db.commit()
    return sync_item(db, item, client)


def disconnect(db: Session, item: PlaidItem, client=None) -> None:
    """Stop syncing this bank and revoke Fiscally Fit's access at Plaid. Its accounts and history stay in Fiscally Fit."""
    try:
        _call(db, "/item/remove", {"access_token": _token(item)}, client)
    except PlaidError as exc:
        log.warning("Plaid /item/remove failed: %s", exc)
    item.status, item.access_token, item.error = "removed", "", None
    db.commit()


# ---------- syncing ----------

KIND = {"depository": "checking", "credit": "credit", "loan": "loan", "investment": "investment", "brokerage": "investment"}
TAX = {"roth": "roth_ira", "ira": "trad_ira", "401k": "401k", "403b": "401k", "457b": "401k", "tsp": "401k",
       "roth 401k": "roth_401k", "hsa": "hsa", "529": "529", "brokerage": "brokerage"}


def _mask_match(db: Session, mask: str | None, kind: str) -> Account | None:
    """A SimpleFIN account of yours that looks like the same account (same last 4 digits, same kind)."""
    if not mask:
        return None
    for a in db.scalars(select(Account).where(Account.owner_id == owner(), Account.simplefin_id.is_not(None),
                                              Account.hidden.is_(False))):
        if (a.simplefin_id or "").startswith("plaid:"):
            continue
        same_kind = a.type == kind or {a.type, kind} <= {"checking", "savings"}
        if same_kind and re.search(rf"(?<!\d){re.escape(mask)}(?!\d)", f"{a.name} {a.display_name or ''}"):
            return a
    return None


def _account(db: Session, item: PlaidItem, a: dict) -> tuple[Account, bool]:
    key = "plaid:" + a["account_id"]
    acct = db.scalar(select(Account).where(Account.simplefin_id == key))
    new = acct is None
    t, sub = a.get("type") or "depository", (a.get("subtype") or "").lower()
    kind = KIND.get(t, "checking")
    if kind == "checking" and sub in ("savings", "money market", "cd", "hsa"):
        kind = "savings"
    if new:
        mask = a.get("mask")
        name = a.get("official_name") or a.get("name") or "Account"
        label = f"{a.get('name') or name}{f' ••{mask}' if mask else ''}"
        acct = Account(simplefin_id=key, name=label, owner_id=item.owner_id, type=kind, book=None)
        twin = _mask_match(db, mask, kind)
        if twin is not None:  # already coming in through SimpleFIN: start hidden so nothing counts twice
            acct.hidden, acct.book = True, twin.book
            acct.payment_match = None
        if kind == "loan" and sub in ("student", "auto"):
            acct.loan_kind = sub
        if kind == "investment" or sub == "hsa":
            acct.tax_type = TAX.get(sub)
        db.add(acct)
    acct.institution = item.institution or acct.institution
    bal = a.get("balances") or {}
    cur = bal.get("current")
    if cur is not None:
        v = Decimal(str(cur))
        acct.balance = -abs(v) if kind in ("credit", "loan") else v
    av = bal.get("available")
    acct.available_balance = Decimal(str(av)) if av is not None and kind not in ("credit", "loan") else acct.available_balance
    acct.balance_date = date.today()
    acct.currency = bal.get("iso_currency_code") or acct.currency or "USD"
    db.flush()
    snap = db.scalar(select(BalanceSnapshot).where(BalanceSnapshot.account_id == acct.id, BalanceSnapshot.date == acct.balance_date))
    if snap:
        snap.balance = acct.balance
    else:
        db.add(BalanceSnapshot(account_id=acct.id, date=acct.balance_date, balance=acct.balance))
    return acct, new


def _payee(t: dict) -> str:
    from .sync import clean_payee
    return (t.get("merchant_name") or clean_payee(t.get("name") or "") or t.get("name") or "")[:255]


def sync_item(db: Session, item: PlaidItem, client=None) -> dict:
    """Pull balances and new/changed/removed transactions for one bank login."""
    if item.status == "removed":
        return {"ok": False, "error": "removed"}
    counts = {"accounts": 0, "new_accounts": 0, "new": 0, "updated": 0, "removed": 0}
    try:
        tok = _token(item)
        accts = _call(db, "/accounts/get", {"access_token": tok}, client)
        if not item.institution and accts.get("item", {}).get("institution_id"):
            item.institution_id = accts["item"]["institution_id"]
        by_id: dict[str, Account] = {}
        for a in accts.get("accounts", []):
            acct, new = _account(db, item, a)
            by_id[a["account_id"]] = acct
            counts["accounts"] += 1
            counts["new_accounts"] += new
        added, modified, removed = [], [], []
        cursor = item.cursor or ""
        for attempt in range(3):
            added, modified, removed, cur = [], [], [], cursor
            try:
                while True:
                    body = {"access_token": tok, "count": 500}
                    if cur:
                        body["cursor"] = cur
                    page = _call(db, "/transactions/sync", body, client)
                    added += page.get("added", [])
                    modified += page.get("modified", [])
                    removed += page.get("removed", [])
                    cur = page.get("next_cursor") or cur
                    if not page.get("has_more"):
                        break
                break
            except PlaidError as exc:
                if exc.code == "TRANSACTIONS_SYNC_MUTATION_DURING_PAGINATION" and attempt < 2:
                    continue  # start this round over from the saved cursor, as Plaid asks
                raise
        new_txs = _apply(db, by_id, added, modified, removed, counts)
        item.cursor = cur
        _liabilities(db, item, tok, by_id, client)
        _holdings(db, item, tok, by_id, client)
        item.status, item.error, item.last_sync = "ok", None, datetime.now(UTC).replace(tzinfo=None)
        db.flush()
        from .autocat import auto_categorize
        counts["categorized"] = auto_categorize(db, [t for t in new_txs if t.category_id is None and not t.category_manual])
        try:
            from .transfers import detect
            counts["transfers"] = detect(db, ids=[t.id for t in new_txs], owner_id=item.owner_id)["filed"]
        except Exception:  # noqa: BLE001
            log.exception("Finding transfers after Plaid sync failed")
        try:
            from .quick_rules import house_moves
            counts["moved_house"] = house_moves(db, new_txs)
        except Exception:  # noqa: BLE001
            log.exception("House rules after Plaid sync failed")
        db.commit()
        from .move_house import settle_moved
        settle_moved(db)
        return {"ok": True, "counts": counts}
    except PlaidError as exc:
        db.rollback()
        item = db.get(PlaidItem, item.id)
        item.status = "needs_login" if exc.code in NEEDS_LOGIN else "error"
        item.error = str(exc)[:500]
        db.commit()
        return {"ok": False, "error": item.error, "needs_login": item.status == "needs_login"}


def _apply(db: Session, by_id: dict, added: list, modified: list, removed: list, counts: dict) -> list[Transaction]:
    new_txs: list[Transaction] = []
    keys = ["plaid:" + t["transaction_id"] for t in added + modified]
    existing = {t.simplefin_id: t for t in db.scalars(select(Transaction).where(Transaction.simplefin_id.in_(keys)))} if keys else {}
    gone = {"plaid:" + r["transaction_id"] for r in removed if r.get("transaction_id")}
    olds = {t.simplefin_id: t for t in db.scalars(select(Transaction).where(Transaction.simplefin_id.in_(gone)))} if gone else {}
    for t in added + modified:
        acct = by_id.get(t["account_id"])
        if acct is None:
            continue
        key = "plaid:" + t["transaction_id"]
        posted = date.fromisoformat(t.get("date") or t.get("authorized_date") or date.today().isoformat())
        amount = -Decimal(str(t.get("amount") or 0))
        desc = (t.get("original_description") or t.get("name") or "").strip()
        tx = existing.get(key)
        if tx is not None:
            tx.posted, tx.amount, tx.pending, tx.description = posted, amount, bool(t.get("pending")), desc
            tx.account_id = acct.id
            counts["updated"] += 1
            continue
        tx = Transaction(account_id=acct.id, simplefin_id=key, posted=posted, amount=amount, description=desc,
                         payee=_payee(t), pending=bool(t.get("pending")), source="plaid", reviewed=False)
        tx.account = acct
        # the posted version of a pending charge: keep what you'd set on the pending one
        old = olds.get("plaid:" + (t.get("pending_transaction_id") or "")) if t.get("pending_transaction_id") else None
        if old is not None:
            for f in ("category_id", "category_manual", "cat_source", "cat_confidence", "notes", "split", "split_a_pct",
                      "contributor", "reviewed", "moved_to", "asset_id", "for_month"):
                setattr(tx, f, getattr(old, f))
            if old.moved_to:  # moved to House while pending: stay hidden here, or it counts on both sides
                tx.duplicate_of = old.duplicate_of
        db.add(tx)
        new_txs.append(tx)
        counts["new"] += 1
    db.flush()
    for old in olds.values():
        # anything pointing at the removed row (a hidden copy) now points at its replacement, if there is one
        repl = next((n for n in new_txs if n.account_id == old.account_id and n.amount == old.amount
                     and abs((n.posted - old.posted).days) <= 7), None)
        if repl is not None:
            for x in db.scalars(select(Transaction).where(Transaction.duplicate_of == old.id)):
                x.duplicate_of = repl.id
        db.delete(old)
        counts["removed"] += 1
    return new_txs


def _holdings(db: Session, item: PlaidItem, tok: str, by_id: dict, client=None) -> None:
    from .holdings import from_plaid
    try:
        from_plaid(db, _call(db, "/investments/holdings/get", {"access_token": tok}, client), by_id)
    except PlaidError as exc:  # no brokerage accounts on this login, or the product isn't enabled
        log.info("No holdings for %s: %s", item.institution, exc)


def _liabilities(db: Session, item: PlaidItem, tok: str, by_id: dict, client=None) -> None:
    try:
        r = _call(db, "/liabilities/get", {"access_token": tok}, client)
    except PlaidError as exc:
        log.info("No liabilities for %s: %s", item.institution, exc)
        return
    lib = r.get("liabilities") or {}
    for c in lib.get("credit") or []:
        a = by_id.get(c.get("account_id"))
        if a is None:
            continue
        aprs = c.get("aprs") or []
        apr = next((x for x in aprs if x.get("apr_type") == "purchase_apr"), aprs[0] if aprs else None)
        if apr and apr.get("apr_percentage") is not None and a.interest_rate is None:
            a.interest_rate = Decimal(str(apr["apr_percentage"]))
        if c.get("minimum_payment_amount") is not None:
            a.monthly_payment = Decimal(str(c["minimum_payment_amount"]))
    for s in (lib.get("student") or []) + (lib.get("mortgage") or []):
        a = by_id.get(s.get("account_id"))
        if a is None:
            continue
        rate = s.get("interest_rate_percentage") or (s.get("interest_rate") or {}).get("percentage")
        if rate is not None and a.interest_rate is None:
            a.interest_rate = Decimal(str(rate))
        pay = s.get("minimum_payment_amount") or s.get("next_monthly_payment")
        if pay is not None:
            a.monthly_payment = Decimal(str(pay))
        orig = s.get("origination_principal_amount")
        if orig is not None and a.original_principal is None:
            a.original_principal = Decimal(str(orig))


def sync_mine(db: Session, client=None) -> dict:
    items = list(db.scalars(select(PlaidItem).where(PlaidItem.owner_id == owner(), PlaidItem.status != "removed")))
    out = {"items": len(items), "ok": 0, "failed": 0, "new": 0, "errors": []}
    for it in items:
        r = sync_item(db, it, client)
        if r.get("ok"):
            out["ok"] += 1
            out["new"] += r["counts"]["new"]
        else:
            out["failed"] += 1
            out["errors"].append(f"{it.institution or 'A bank'}: {r.get('error')}")
    if out["ok"]:
        from .sync import _relink_receipts
        _relink_receipts(db, out)
    return out


def has_items(db: Session) -> bool:
    return db.scalar(select(PlaidItem.id).where(PlaidItem.owner_id == owner(), PlaidItem.status != "removed").limit(1)) is not None


# ---------- switching an account from SimpleFIN to Plaid ----------

def switch_to_plaid(db: Session, plaid_acct: Account, sf_acct: Account) -> dict:
    """Use the Plaid copy of an account from now on: bring the SimpleFIN history over (matching charges keep your
    categories and notes; older ones move across), then hide the SimpleFIN copy."""
    from .duplicates import absorb
    plaid_rows = list(db.scalars(select(Transaction).where(Transaction.account_id == plaid_acct.id)))
    taken: set[int] = set()
    merged = moved = 0
    for t in db.scalars(select(Transaction).where(Transaction.account_id == sf_acct.id,
                                                    or_(Transaction.duplicate_of.is_(None), Transaction.moved_to.is_not(None)))):
        twin = next((p for p in plaid_rows if p.id not in taken and p.amount == t.amount and abs((p.posted - t.posted).days) <= 4), None)
        if twin is not None:
            taken.add(twin.id)
            absorb(db, twin, t)
            merged += 1
        else:
            t.account_id = plaid_acct.id
            moved += 1
    for f in ("book", "display_name", "loan_kind", "tax_type", "interest_rate", "original_principal", "monthly_payment", "payment_match"):
        if getattr(sf_acct, f) is not None and getattr(plaid_acct, f) in (None, ""):
            setattr(plaid_acct, f, getattr(sf_acct, f))
    plaid_acct.hidden, sf_acct.hidden = False, True
    db.commit()
    return {"matched": merged, "moved": moved}


def item_json(db: Session, it: PlaidItem) -> dict:
    accts = list(db.scalars(select(Account).where(Account.simplefin_id.like("plaid:%"), Account.owner_id == it.owner_id)))
    mine = []
    for a in accts:  # accounts are matched to the login by bank name (no Plaid call just to list)
        if a.institution == it.institution:
            twin = _mask_match(db, (re.search(r"••(\d{2,4})$", a.name) or [None, None])[1], a.type) if a.hidden else None
            mine.append({"id": a.id, "name": a.label, "type": a.type, "book": a.book, "hidden": a.hidden,
                         "balance": float(a.balance or 0), "simplefin_twin": {"id": twin.id, "name": twin.label} if twin else None})
    return {"id": it.id, "institution": it.institution or "Bank", "status": it.status, "error": it.error,
            "last_sync": it.last_sync.isoformat() if it.last_sync else None, "accounts": mine}
