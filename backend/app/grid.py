"""Spreadsheet-style view of the House book: one row per bill (and per person), one column per month.

Cells are the sum of everything in that bill/month. Typing a value writes a hand-entered amount on the
"Spreadsheet history" account; if bank (synced) charges already exist in the cell, the hand-entered part is
the difference, so the cell shows exactly what was typed while the bank charges stay untouched.
"""
from collections import defaultdict
from datetime import date
from decimal import Decimal

from sqlalchemy import and_, delete, select
from sqlalchemy.orm import Session

from .billing_month import locked_out, month_of
from .house import month_summary, people
from .models import Account, Category, CellLock, Transaction
from .stats import add_months, f

LEDGER_ACCOUNT = "Spreadsheet history"
LEDGER_SOURCES = ("import", "grid")
ZERO = Decimal("0")


def ledger_account(db: Session) -> Account:
    acct = db.scalar(select(Account).where(Account.name == LEDGER_ACCOUNT, Account.is_manual.is_(True)))
    if not acct:
        acct = Account(name=LEDGER_ACCOUNT, book="house", type="other", is_manual=True, balance=ZERO)
        db.add(acct)
        db.flush()
    return acct


def _row_key(kind: str, category_id: int | None, split: str, contributor: str | None) -> str:
    return f"{kind}:{category_id or 0}:{split}:{contributor or ''}"


def _house_txs(db: Session, start: date, end: date, keep_locked: bool = False) -> list[Transaction]:
    """Every House transaction the spreadsheet counts for the months start (inclusive) to end (exclusive):
    by the month each payment is for, so a bill paid on the 1st can count for the month before."""
    from .billing_month import house_txs
    return house_txs(db, start, end, keep_locked=keep_locked)


def _place(t: Transaction, by_id: dict, ppl: dict) -> tuple[str, dict, Decimal] | None:
    """Which spreadsheet row a transaction lands in, that row's details, and the amount it adds to the cell.

    None means the spreadsheet leaves it out (for example a refund in a contribution category)."""
    cat = by_id.get(t.category_id) if t.category_id else None
    kind = cat.kind if cat else ("expense" if t.amount < 0 else "contribution")
    if kind == "expense":
        split = t.split if t.split in ("a", "b") else "shared"
        label = (cat.name if cat else "Uncategorized") + (f" · {ppl[split]}" if split in ("a", "b") else "")
        return (_row_key("bill", t.category_id, split, None),
                dict(kind="bill", category_id=t.category_id, split=split, contributor=None, label=label,
                     color=cat.color if cat else "#8E8E93", editable=cat is not None),
                -t.amount)
    if kind == "contribution" and t.amount > 0:
        who = t.contributor if t.contributor in ("a", "b") else None
        return (_row_key("contribution", t.category_id, "shared", who),
                dict(kind="contribution", category_id=t.category_id, split="shared", contributor=who,
                     label=f"Put in by {ppl[who]}" if who else "Put in (not tagged)", color="#30D158",
                     editable=who is not None and cat is not None),
                t.amount)
    return None


def _split_label(t: Transaction, ppl: dict) -> str:
    if t.split in ("a", "b"):
        return f"{ppl[t.split]} only"
    if t.split == "custom" and t.split_a_pct is not None:
        a = float(t.split_a_pct)
        return f"{ppl['a']} {a:g}% / {ppl['b']} {100 - a:g}%"
    return "50/50"


def cell_transactions(db: Session, year: int, month: int, key: str | None = None, kind: str | None = None) -> dict:
    """The transactions behind one spreadsheet cell.

    Give `key` for a single row's cell, or `kind` ("bill" / "contribution") for every row of that kind
    (the Total row). Amounts are signed the way the cell adds them up, so they sum to the cell's value."""
    ppl = people()
    cats = list(db.scalars(select(Category).where(Category.book == "house")))
    by_id = {c.id: c for c in cats}
    ledger = ledger_account(db)
    db.commit()
    start = date(year, month, 1)
    items, label = [], None
    txs = _house_txs(db, start, add_months(start, 1), keep_locked=True)
    out = locked_out(db, txs)
    for t in txs:
        placed = _place(t, by_id, ppl)
        if placed is None:
            continue
        row_key, m, value = placed
        if key is not None and row_key != key:
            continue
        if kind is not None and m["kind"] != kind:
            continue
        if key is not None:
            label = m["label"]
        manual = t.account_id == ledger.id and t.source in LEDGER_SOURCES
        items.append({
            "id": t.id, "posted": t.posted.isoformat(), "amount": f(value),
            "payee": t.payee or "", "description": t.description or "",
            "account": ledger.name if manual else (t.account.display_name or t.account.name),
            "category": t.category.name if t.category else None, "row": m["label"],
            "kind": m["kind"], "split": _split_label(t, ppl) if m["kind"] == "bill" else None,
            "split_code": t.split if m["kind"] == "bill" else None,
            "split_a_pct": float(t.split_a_pct) if m["kind"] == "bill" and t.split_a_pct is not None else None,
            "contributor": t.contributor if m["kind"] == "contribution" else None,
            "manual": manual, "pending": t.pending, "posted_month": t.posted.strftime("%Y-%m"),
            "for_month": t.for_month.strftime("%Y-%m") if t.for_month else None,
            "moved": month_of(t) != t.posted.replace(day=1),
            "not_counted": t.id in out,  # in a locked cell: listed, not added up
        })
    items.sort(key=lambda i: (i["posted"], i["id"]))
    synced = sum(i["amount"] for i in items if not i["manual"] and not i["not_counted"])
    manual_sum = sum(i["amount"] for i in items if i["manual"])
    cat_obj = None
    if key is not None and items:
        cat_obj = db.get(Transaction, items[0]["id"]).category
    early = cat_obj.early_days if cat_obj is not None else None
    return {"year": year, "month": month, "key": key, "kind": kind, "label": label,
            "category_id": cat_obj.id if cat_obj is not None else None, "category_name": cat_obj.name if cat_obj is not None else None,
            "early_days": early, "locked": _is_locked(db, start, key),
            "transactions": items, "total": round(synced + manual_sum, 2),
            "synced": round(synced, 2), "manual": round(manual_sum, 2)}


def get_grid(db: Session, year: int) -> dict:
    ppl = people()
    cats = list(db.scalars(select(Category).where(Category.book == "house").order_by(Category.name)))
    by_id = {c.id: c for c in cats}
    ledger = ledger_account(db)
    db.commit()
    txs = _house_txs(db, date(year, 1, 1), date(year + 1, 1, 1))

    cells: dict[str, dict[int, dict]] = defaultdict(lambda: defaultdict(lambda: {"manual": ZERO, "synced": ZERO, "n_manual": 0}))
    meta: dict[str, dict] = {}

    def add_meta(key, **kw):
        meta.setdefault(key, kw)

    for t in txs:
        placed = _place(t, by_id, ppl)
        if placed is None:
            continue
        key, m, value = placed
        add_meta(key, **m)
        manual = t.account_id == ledger.id and t.source in LEDGER_SOURCES
        c = cells[key][month_of(t).month]
        if manual:
            c["manual"] += value
            c["n_manual"] += 1
        else:
            c["synced"] += value

    # Always offer a row for every bill category, each person's phone, and each person's money put in.
    contrib = next((c for c in cats if c.kind == "contribution"), None)
    for c in cats:
        if c.kind == "expense":
            add_meta(_row_key("bill", c.id, "shared", None), kind="bill", category_id=c.id, split="shared",
                     contributor=None, label=c.name, color=c.color, editable=True)
            if c.name == "Phone":
                for p in ("a", "b"):
                    add_meta(_row_key("bill", c.id, p, None), kind="bill", category_id=c.id, split=p,
                             contributor=None, label=f"Phone · {ppl[p]}", color=c.color, editable=True)
    if contrib:
        for p in ("a", "b"):
            add_meta(_row_key("contribution", contrib.id, "shared", p), kind="contribution", category_id=contrib.id,
                     split="shared", contributor=p, label=f"Put in by {ppl[p]}", color="#30D158", editable=True)

    locks = {(lk.month, lk.category_id, lk.slot) for lk in db.scalars(select(CellLock))}
    rows = []
    for key, m in meta.items():
        months = []
        for mo in range(1, 13):
            c = cells.get(key, {}).get(mo)
            if c and (c["n_manual"] or c["synced"]):
                months.append({"total": f(c["manual"] + c["synced"]), "synced": f(c["synced"]), "manual": f(c["manual"]),
                               "locked": (date(year, mo, 1), m["category_id"], (m["contributor"] or "") if m["kind"] == "contribution"
                                          else m["split"]) in locks})
            else:
                months.append(None)
        filled = [x["total"] for x in months if x is not None]
        rows.append({"key": key, **m, "months": months, "total": round(sum(filled), 2),
                     "average": round(sum(filled) / len(filled), 2) if filled else None})
    order = {"bill": 0, "contribution": 1}
    rows.sort(key=lambda r: (order[r["kind"]], r["total"] == 0 and all(x is None for x in r["months"]), -r["total"], r["label"]))

    summary = []
    for mo in range(1, 13):
        s = month_summary(db, year, mo)
        summary.append({"total": s["total"], "share_a": s["share"]["a"], "share_b": s["share"]["b"],
                        "put_in_a": s["contributed"]["a"], "put_in_b": s["contributed"]["b"],
                        "owed_a": s["owed"]["a"], "owed_b": s["owed"]["b"]})
    return {"year": year, "people": ppl, "rows": rows, "summary": summary}


def set_cell(db: Session, year: int, month: int, category_id: int, split: str, contributor: str | None,
             amount: Decimal | None) -> None:
    """Make the cell show `amount` (None clears the hand-entered part)."""
    cat = db.get(Category, category_id)
    if not cat or cat.book != "house":
        raise ValueError("Unknown house category")
    is_contrib = cat.kind == "contribution"
    if is_contrib and contributor not in ("a", "b"):
        raise ValueError("Say who put the money in")
    if split not in ("shared", "a", "b"):
        raise ValueError("Unknown split")
    ledger = ledger_account(db)
    start = date(year, month, 1)
    end = add_months(start, 1)
    in_cell = [Transaction.category_id == category_id, Transaction.posted >= start, Transaction.posted < end,
               Transaction.pending.is_(False)]
    if is_contrib:
        in_cell.append(Transaction.contributor == contributor)
    elif split == "shared":
        in_cell.append(Transaction.split.in_(("shared", "custom")))
    else:
        in_cell.append(Transaction.split == split)
    db.execute(delete(Transaction).where(and_(Transaction.account_id == ledger.id,
                                              Transaction.source.in_(LEDGER_SOURCES), *in_cell)))
    if amount is None:
        db.commit()
        return
    from .billing_month import house_txs
    synced_rows = [t for t in house_txs(db, start, end) if t.account_id != ledger.id and t.category_id == category_id
                   and ((t.contributor == contributor and t.amount > 0) if is_contrib else
                        (t.split in ("shared", "custom") if split == "shared" else t.split == split))]
    synced = sum(((t.amount if is_contrib else -t.amount) for t in synced_rows), ZERO)
    part = amount - synced
    if part != 0 or synced == 0:
        db.add(Transaction(account_id=ledger.id, posted=start, amount=part if is_contrib else -part,
                           description="Entered in spreadsheet" if synced == 0 else "Spreadsheet adjustment",
                           payee=cat.name, category_id=category_id, category_manual=True,
                           split="shared" if is_contrib else split,
                           contributor=contributor if is_contrib else None, source="grid"))
    db.commit()


def _is_locked(db: Session, month: date, key: str | None) -> bool:
    parts = (key or "").split(":")
    if len(parts) != 4 or not parts[1].isdigit():
        return False
    _kind, cat, split, who = parts
    slot = who if _kind == "contribution" else split
    return db.scalar(select(CellLock.id).where(CellLock.month == month, CellLock.category_id == int(cat),
                                               CellLock.slot == slot)) is not None


def lock_cell(db: Session, year: int, month: int, category_id: int, split: str, contributor: str | None,
              locked: bool) -> None:
    """Lock a cell to the amount it shows now (syncs and imports stop changing it), or unlock it.
    Unlocking removes the typed amount, so the bank charges aren't counted on top of it."""
    cat = db.get(Category, category_id)
    if not cat or cat.book != "house":
        raise ValueError("Unknown house category")
    slot = (contributor or "") if cat.kind == "contribution" else split
    start = date(year, month, 1)
    where = (CellLock.month == start, CellLock.category_id == category_id, CellLock.slot == slot)
    if not locked:
        db.execute(delete(CellLock).where(*where))
        db.commit()
        set_cell(db, year, month, category_id, split, contributor, None)
        return
    if db.scalar(select(CellLock.id).where(*where)):
        return
    key = _row_key("contribution" if cat.kind == "contribution" else "bill", category_id,
                   "shared" if cat.kind == "contribution" else split, contributor if cat.kind == "contribution" else None)
    now = Decimal(str(cell_transactions(db, year, month, key=key)["total"]))
    db.add(CellLock(month=start, category_id=category_id, slot=slot))
    db.commit()
    set_cell(db, year, month, category_id, split, contributor, now)  # bank part is 0 now, so this writes the full amount
