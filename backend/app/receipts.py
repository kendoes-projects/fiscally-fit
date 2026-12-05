"""Receipt photos: stored right away, read overnight by a vision model in Ollama, then matched to a purchase."""
import base64
import json
import logging
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session, undefer

from . import settings_store
from .access import account_clause, acting_as, has_house, owner
from .models import Account, Item, Receipt, Transaction

log = logging.getLogger("finance")
MAX_IMAGE = 8 * 1024 * 1024
SUPPLY_CATEGORIES = ["Groceries", "Cleaning", "Pets", "Bathroom", "Kitchen", "Household", "Filters & parts"]
SCHEMA = {"type": "object", "properties": {
    "merchant": {"type": "string"}, "date": {"type": "string", "description": "YYYY-MM-DD"},
    "total": {"type": "number"},
    "items": {"type": "array", "items": {"type": "object", "properties": {
        "name": {"type": "string"}, "quantity": {"type": "number"}, "price": {"type": "number"},
        "supply": {"type": "boolean", "description": "true for a consumable you'd keep stock of at home"},
        "supply_name": {"type": "string", "description": "short generic shelf name, e.g. 'Paper towels'"},
        "supply_category": {"type": "string", "enum": SUPPLY_CATEGORIES},
        "units": {"type": "number", "description": "how many units this adds to the shelf, e.g. 2 packs of 6 rolls = 12"}},
        "required": ["name"]}}},
    "required": ["merchant", "total", "items"]}
PROMPT = ("Read this store receipt. Return the store name, the purchase date as YYYY-MM-DD, the final total actually paid "
          "(after tax and discounts), and each item bought with its quantity and line price. Write item names in plain "
          "words (e.g. 'Clorox bleach', not codes). Leave out tax, subtotal and payment lines.\n"
          "For each item also say whether it is a household supply: a consumable someone keeps a count of at home "
          "(groceries and pantry food, cleaning products, paper goods, toiletries, pet food and litter, filters, batteries, "
          "light bulbs). Tools, electronics, clothes, furniture, gifts and restaurant meals are not supplies. For supplies, "
          "give a short generic shelf name (e.g. 'Paper towels', 'Cat litter', 'Dish soap' - no brand or size), a category "
          "from the list, and the number of units it adds to the shelf (multiply packs by the count inside when it's printed, "
          "e.g. 2 x 6-roll packs = 12; otherwise use the quantity).")


def add_receipt(db: Session, data: bytes, content_type: str, transaction_id: int | None = None,
                note: str | None = None) -> Receipt:
    if not content_type.startswith("image/"):
        raise ValueError("Upload a photo of the receipt")
    if len(data) > MAX_IMAGE:
        raise ValueError("That photo is too big (8 MB max)")
    r = Receipt(image=data, content_type=content_type, status="waiting", note=note, owner_id=owner())
    if transaction_id:
        t = db.get(Transaction, transaction_id)
        from .access import can_see_account
        if t and can_see_account(t.account):
            r.transaction_id = t.id
            t.receipt_wanted = False
    db.add(r)
    db.commit()
    return r


def waiting_requests(db: Session) -> list[Transaction]:
    return list(db.scalars(select(Transaction).join(Account).where(
        Transaction.receipt_wanted.is_(True), Transaction.duplicate_of.is_(None), Account.hidden.is_(False),
        account_clause(Account))
        .order_by(Transaction.posted.desc())))


def skip_request(db: Session, tx_id: int) -> None:
    t = db.get(Transaction, tx_id)
    if t:
        t.receipt_wanted = False
        db.commit()


def receipt_json(r: Receipt, db: Session | None = None) -> dict:
    tx = db.get(Transaction, r.transaction_id) if (db and r.transaction_id) else None
    return {"id": r.id, "status": r.status, "merchant": r.merchant,
            "date": r.receipt_date.isoformat() if r.receipt_date else None,
            "total": float(r.total) if r.total is not None else None,
            "items": json.loads(r.items_json) if r.items_json else [], "error": r.error, "note": r.note,
            "uploaded_at": r.uploaded_at.isoformat() if r.uploaded_at else None,
            "processed_at": r.processed_at.isoformat() if r.processed_at else None,
            "image_url": f"/api/receipts/{r.id}/image",
            "transaction": {"id": tx.id, "payee": tx.payee or tx.description, "amount": float(tx.amount),
                            "posted": tx.posted.isoformat(), "account": tx.account.label if tx.account else None}
            if tx else None}


VISION_HINT = "qwen2.5vl:7b, gemma3:4b or llama3.2-vision"


def can_see_images(url: str, model: str, client: httpx.Client | None = None) -> bool | None:
    """Ask Ollama whether a model can read pictures. None = couldn't tell (older Ollama, or not reachable)."""
    try:
        resp = (client or httpx.Client(timeout=10)).post(url + "/api/show", json={"model": model})
        if resp.status_code >= 400:
            return None
        caps = resp.json().get("capabilities")
        return None if caps is None else "vision" in caps
    except (httpx.HTTPError, ValueError):
        return None


def _vision_model(db: Session) -> tuple[str, str]:
    from .ai import get_settings
    cfg = get_settings(db)
    return cfg["url"], settings_store.get(db, "ollama_vision_model", "") or ""


def read_receipt(db: Session, r: Receipt, client: httpx.Client | None = None) -> None:
    from . import ai
    img = db.scalar(select(Receipt.image).where(Receipt.id == r.id))
    if ai.route(db, "receipts") == "cloud":  # the bigger hosted model, if you picked it for receipts
        data = json.loads(ai.cloud_chat(db, "", PROMPT, SCHEMA, images=[(r.content_type or "image/jpeg", base64.b64encode(img).decode())],
                                        timeout=300))
    else:
        url, model = _vision_model(db)
        if not model:
            raise RuntimeError("No vision model picked in Settings → Local AI")
        body = {"model": model, "stream": False, "keep_alive": "10m", "format": SCHEMA, "options": {"temperature": 0},
                "messages": [{"role": "user", "content": PROMPT, "images": [base64.b64encode(img).decode()]}]}
        client = client or httpx.Client(timeout=httpx.Timeout(600.0, connect=10.0))
        resp = client.post(url + "/api/chat", json=body)
        if resp.status_code >= 400:
            try:
                err = str(resp.json().get("error") or resp.text)
            except ValueError:
                err = resp.text
            if "image input is not supported" in err or "mmproj" in err or "does not support" in err.lower():
                raise RuntimeError(f"{model} can't read pictures. Pick a vision model for receipts in Settings → Local AI "
                                   f"(for example qwen2.5vl:7b, gemma3:4b or llama3.2-vision).")
            raise RuntimeError(f"Ollama ({model}) returned an error: {err[:300]}")
        data = json.loads(resp.json()["message"]["content"])
    r.merchant = (data.get("merchant") or "").strip()[:160] or None
    try:
        r.receipt_date = date.fromisoformat(str(data.get("date"))[:10])
    except ValueError:
        r.receipt_date = None
    try:
        r.total = Decimal(str(data.get("total"))).quantize(Decimal("0.01"))
    except (InvalidOperation, TypeError):
        r.total = None
    items = []
    for it in data.get("items") or []:
        name = str(it.get("name", "")).strip()
        if name:
            row = {"name": name[:120], "quantity": it.get("quantity") or 1, "price": it.get("price")}
            if isinstance(it.get("supply"), bool):
                row["supply"] = it["supply"]
            if it.get("supply_name"):
                row["supply_name"] = str(it["supply_name"]).strip()[:60]
            if it.get("supply_category") in SUPPLY_CATEGORIES:
                row["supply_category"] = it["supply_category"]
            if isinstance(it.get("units"), (int, float)) and it["units"] > 0:
                row["units"] = it["units"]
            items.append(row)
    r.items_json = json.dumps(items)
    r.status, r.error, r.processed_at = "done", None, datetime.now()
    if not r.transaction_id:
        match = find_match(db, r)
        if match:
            r.transaction_id = match.id
            match.receipt_wanted = False
    db.commit()


def _words(text: str | None) -> set[str]:
    import re
    return {w for w in re.findall(r"[a-z]{3,}", (text or "").lower()) if w not in {"the", "store", "inc", "llc", "pos", "debit", "purchase", "card"}}


def _same_store(r: Receipt, t: Transaction) -> bool:
    a, b = _words(r.merchant), _words(f"{t.payee} {t.description}")
    if a & b:
        return True
    m, p = (r.merchant or "").lower().replace(" ", ""), (t.payee or "").lower().replace(" ", "")
    return bool(m and p) and SequenceMatcher(None, m[:12], p[:12]).ratio() >= 0.7


def find_match(db: Session, r: Receipt, days: int = 5) -> Transaction | None:
    """The charge this receipt is for: same total (± 5 cents) within a few days of the receipt date. A restaurant charge
    that's higher than the receipt (a tip added later, up to 35%) also counts when the store name matches.
    Posted charges win over pending ones."""
    if r.total is None:
        return None
    around = r.receipt_date or (r.uploaded_at.date() if r.uploaded_at else date.today())
    linked = set(db.scalars(select(Receipt.transaction_id).where(Receipt.transaction_id.is_not(None), Receipt.id != r.id)))
    rows = [t for t in db.scalars(select(Transaction).join(Account).where(
        Transaction.posted >= around - timedelta(days=days), Transaction.posted <= around + timedelta(days=days),
        Transaction.duplicate_of.is_(None), Transaction.has_parts.is_not(True), Transaction.amount < 0,
        account_clause(Account))) if t.id not in linked]
    exact = [t for t in rows if abs(-t.amount - r.total) <= Decimal("0.05")]
    tipped = [t for t in rows if r.total + Decimal("0.05") < -t.amount <= r.total * Decimal("1.35") and _same_store(r, t)]
    # best: same amount + same store; then the same store with a tip; then the same amount anywhere
    ranked = ([(0, t) for t in exact if _same_store(r, t)] + [(1, t) for t in tipped]
              + [(2, t) for t in exact if not _same_store(r, t)])
    ranked.sort(key=lambda x: (x[0], x[1].pending, not x[1].receipt_wanted, abs((x[1].posted - around).days)))
    return ranked[0][1] if ranked else None


def recheck(db: Session, days: int = 35, reread: bool = False) -> dict:
    """Look again at your receipts from the last `days` days. A receipt scanned before its charge showed up (or matched
    to a pending charge that has since posted) gets linked to the posted charge. With reread=True, receipts that
    couldn't be read, or still have no charge, are queued to be read again by the AI."""
    since = datetime.now() - timedelta(days=days)
    out = {"checked": 0, "linked": 0, "moved": 0, "queued": 0, "still_unmatched": 0}
    for r in db.scalars(select(Receipt).where(Receipt.owner_id == owner(), Receipt.uploaded_at >= since)):
        out["checked"] += 1
        if r.status == "waiting" or r.link_manual:
            continue
        tx = db.get(Transaction, r.transaction_id) if r.transaction_id else None
        if r.transaction_id and tx is None:  # its pending charge was replaced by the posted one
            r.transaction_id = None
        if tx is not None and tx.pending:
            posted = find_match(db, r, days=8)
            if posted is not None and not posted.pending and posted.id != tx.id:
                r.transaction_id = posted.id
                posted.receipt_wanted = False
                out["moved"] += 1
            continue
        if tx is not None:
            continue
        if r.status in ("done", "reviewed"):
            m = find_match(db, r, days=8)
            if m is not None:
                r.transaction_id = m.id
                m.receipt_wanted = False
                out["linked"] += 1
                continue
        if reread and r.status in ("done", "failed") :
            r.status, r.error = "waiting", None
            out["queued"] += 1
        else:
            out["still_unmatched"] += 1
    db.commit()
    return out


def recheck_everyone(db: Session, days: int = 35) -> None:
    """After a bank sync and every night: link receipts whose charges have now posted (no AI, just matching)."""
    from .models import User
    for u in list(db.scalars(select(User).where(User.active.is_not(False)))):
        with acting_as(u):
            try:
                recheck(db, days)
            except Exception:  # noqa: BLE001
                db.rollback()
                log.exception("Receipt recheck failed for %s", u.username)


def unload(db: Session, client: httpx.Client | None = None) -> None:
    """Ask Ollama to drop the vision model from GPU memory right away."""
    url, model = _vision_model(db)
    if not model:
        return
    try:
        (client or httpx.Client(timeout=30)).post(url + "/api/generate", json={"model": model, "keep_alive": 0})
    except httpx.HTTPError:
        pass


def process_pending(db: Session, client=None, limit: int = 25) -> dict:
    pending = list(db.scalars(select(Receipt).where(Receipt.status == "waiting").order_by(Receipt.id).limit(limit)))
    done = failed = 0
    if not pending:
        return {"done": 0, "failed": 0}
    from .models import User
    readers: dict[int, list] = {}
    for r in pending:
        try:
            uploader = db.get(User, r.owner_id) if r.owner_id else None
            if uploader is None:
                raise RuntimeError("The person who uploaded this receipt no longer has an account")
            with acting_as(uploader):  # match only to purchases the uploader can see
                read_receipt(db, r, client)
            readers.setdefault(uploader.id, []).append(r.id)
            done += 1
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            r = db.get(Receipt, r.id)
            r.status, r.error, r.processed_at = "failed", str(exc)[:500], datetime.now()
            db.commit()
            failed += 1
            log.warning("Receipt %s failed: %s", r.id, exc)
    unload(db, client)
    from .notify import notify
    for uid, ids in readers.items():
        u = db.get(User, uid)
        with acting_as(u):
            ready = 0
            if has_house():
                for rid in ids:
                    rr = db.get(Receipt, rid)
                    ready += sum(1 for ln in supply_draft(db, rr)["lines"] if ln["action"] != "skip")
            body = (f"{ready} Supplies update{'s are' if ready != 1 else ' is'} filled in and waiting for your OK."
                    if ready else "Check what was read.")
            notify(db, f"receipts-read:{date.today()}", f"Read {len(ids)} receipt{'s' if len(ids) > 1 else ''} overnight",
                   body, "/receipts", "receipt", "receipt", 2, client=client)
    return {"done": done, "failed": failed}


def _best_match(name: str, supplies: list) -> tuple[object | None, float]:
    name = name.lower().strip()
    best, score = None, 0.0
    for s in supplies:
        sn = s.name.lower().strip()
        if not sn or not name:
            continue
        sc = 1.0 if (sn == name or f" {sn} " in f" {name} " or f" {name} " in f" {sn} ") else SequenceMatcher(None, sn, name).ratio()
        if sc > score:
            best, score = s, sc
    return best, score


def supply_draft(db: Session, r: Receipt) -> dict:
    """A ready-to-confirm Supplies update for this receipt: lines matching what you already track are added to,
    new household supplies become new items, everything else is left out. Nothing is saved here."""
    items = json.loads(r.items_json) if r.items_json else []
    house = has_house()
    supplies = list(db.scalars(select(Item).order_by(Item.name))) if house else []
    lines = []
    for idx, it in enumerate(items):
        qty = it.get("quantity") or 1
        units = it.get("units") or qty
        try:
            units = max(1, round(float(units), 2))
        except (TypeError, ValueError):
            units = 1
        shelf = (it.get("supply_name") or "").strip()
        is_supply = it.get("supply")  # None on receipts read before this feature
        best, score = (None, 0.0)
        for candidate in [shelf, it["name"]] if shelf else [it["name"]]:
            b, sc = _best_match(candidate, supplies)
            if sc > score:
                best, score = b, sc
        matched = best if best is not None and score >= 0.72 else None
        if matched is not None and is_supply is not False:
            action = "add"
        elif is_supply and house:
            action = "new"
        else:
            action = "skip"
        cat = it.get("supply_category") if it.get("supply_category") in SUPPLY_CATEGORIES else "Household"
        lines.append({
            "index": idx, "name": it["name"], "quantity": qty, "price": it.get("price"), "units": units,
            "supply": is_supply, "action": action,
            "item_id": matched.id if matched is not None else None,
            "item_name": matched.name if matched is not None else None,
            "item_quantity": float(matched.quantity) if matched is not None else None,
            "new_name": shelf or it["name"][:60], "new_category": cat,
        })
    return {"house": house, "categories": SUPPLY_CATEGORIES, "lines": lines,
            "supplies": [{"id": s.id, "name": s.name, "quantity": float(s.quantity), "unit": s.unit} for s in supplies]}


def supply_matches(db: Session, r: Receipt) -> list[dict]:  # older callers
    return supply_draft(db, r)["lines"]


def apply_to_supplies(db: Session, r: Receipt, picks: list[dict]) -> dict:
    """Save the confirmed lines: add to existing items, or create new ones (reusing an item with the same name)."""
    from .home import adjust
    updated = created = 0
    if has_house():
        for p in picks:
            add = Decimal(str(p.get("add") or 1))
            if add <= 0:
                continue
            it = db.get(Item, p.get("item_id")) if p.get("item_id") else None
            if it is None and p.get("action") == "new" and str(p.get("name") or "").strip():
                name = str(p["name"]).strip()[:120]
                it = db.scalar(select(Item).where(func.lower(Item.name) == name.lower()))
                if it is None:
                    cat = p.get("category") if p.get("category") in SUPPLY_CATEGORIES else "Household"
                    it = Item(name=name, category=cat, quantity=Decimal("0"),
                              notes=f"Added from a {r.merchant or 'store'} receipt")
                    db.add(it)
                    db.flush()
                    created += 1
                else:
                    updated += 1
            elif it is not None:
                updated += 1
            else:
                continue
            adjust(db, it, add)
            it.on_list = False
    r.status = "reviewed"
    db.commit()
    return {"updated": updated, "created": created}


def get_image(db: Session, rid: int):
    r = db.scalar(select(Receipt).options(undefer(Receipt.image)).where(Receipt.id == rid))
    return (r.image, r.content_type) if r else None


def visible_receipts(db: Session, limit: int = 100) -> list[Receipt]:
    """Your own receipts, plus receipts for House purchases if you're on the House side."""
    rows = list(db.scalars(select(Receipt).order_by(Receipt.uploaded_at.desc(), Receipt.id.desc()).limit(500)))
    out = []
    for r in rows:
        if r.owner_id == owner():
            out.append(r)
        elif has_house() and r.transaction_id:
            t = db.get(Transaction, r.transaction_id)
            if t and t.account and t.account.book == "house":
                out.append(r)
    return out[:limit]


def can_see_receipt(db: Session, r: Receipt | None) -> bool:
    return r is not None and r in visible_receipts(db, 500)
