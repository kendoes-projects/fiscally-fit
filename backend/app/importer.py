"""One-time import of the household-bills spreadsheet (rows = bills, columns = months)."""
import csv
import io
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy import delete
from sqlalchemy.orm import Session

from . import config
from .house import _shares, split_cost
from .models import Transaction
from .seed import category_by_name
from .stats import add_months, f

IMPORT_ACCOUNT = "Spreadsheet history"

ROW_MAP = {
    "WATER": "Water", "ELECTRIC": "Electric", "GAS": "Gas (utility)", "INTERNET": "Internet",
    "FOOD": "Food", "RENT": "Rent", "CAT FOOD": "Cat food", "CAT SUPPLIES": "Cat supplies", "PET FOOD": "Pet food", "PET SUPPLIES": "Pet supplies",
    "HOUSE SUPPLIES": "House supplies", "APARTMENT DEPOSIT": "Deposit",
    "RENTER'S INSURANCE": "Renter's insurance", "RENTERS INSURANCE": "Renter's insurance",
    "MOVING COSTS": "Moving & one-time",
}
SUMMARY_PREFIXES = ("PHONE TOTAL", "TOTAL MONTHLY", "TOTAL SPENT", "BILL TYPE", "MONTH", "DUE AFTER")
SUMMARY_SUFFIXES = (" BILLS", " YEAR TOTAL")


def parse_amount(raw: str) -> Decimal | None:
    s = (raw or "").strip().replace("$", "").replace(",", "")
    if s in ("", "-", "—"):
        return None
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def _person(label: str) -> str | None:
    from .house import people
    up = label.upper()
    p = people()
    for slot, names in (("a", {p["a"], config.PERSON_A}), ("b", {p["b"], config.PERSON_B})):
        if any(n and n.upper().split()[0] in up for n in names):
            return slot
    return None


def parse(content: str, start_year: int, start_month: int, through: date | None = None) -> dict:
    """Returns {entries:[...], skipped:[...], months:[...]}. Nothing is written."""
    rows = list(csv.reader(io.StringIO(content)))
    if not rows:
        raise ValueError("The file is empty.")
    header = rows[0]
    month_cols = []
    for i, cell in enumerate(header[1:], start=1):
        if not cell.strip() or "AVG" in cell.upper():
            break
        month_cols.append(i)
    through = through or date.today().replace(day=1)
    col_dates = {col: add_months(date(start_year, start_month, 1), n) for n, col in enumerate(month_cols)}
    entries, skipped = [], []
    for row in rows[1:]:
        if not row or not row[0].strip():
            continue
        label = row[0].strip()
        up = label.upper()
        kind, category, split, contributor = None, None, "shared", None
        if up in ROW_MAP:
            kind, category = "bill", ROW_MAP[up]
        elif "PHONE" in up and not up.startswith("PHONE TOTAL") and _person(label):
            kind, category, split = "bill", "Phone", _person(label)
        elif up.startswith("CREDITS") and _person(label):
            kind, category, contributor = "credit", "Contributions", _person(label)
        elif up.startswith(SUMMARY_PREFIXES) or up.endswith(SUMMARY_SUFFIXES):
            skipped.append({"row": label, "reason": "summary row — recalculated by the app"})
            continue
        else:
            skipped.append({"row": label, "reason": "not recognised"})
            continue
        for col in month_cols:
            if col >= len(row):
                continue
            amt = parse_amount(row[col])
            if amt is None:
                continue
            d = col_dates[col]
            if d > through:
                continue
            entries.append({"date": d, "kind": kind, "category": category, "split": split,
                            "contributor": contributor, "amount": amt, "label": label})
    months = summarize_entries(entries)
    future = [col_dates[c].isoformat() for c in month_cols if col_dates[c] > through]
    covered = [col_dates[c] for c in month_cols if col_dates[c] <= through]
    return {"entries": entries, "skipped": skipped, "months": months, "excluded_future_months": future,
            "range": (min(covered), max(covered)) if covered else None}


def summarize_entries(entries: list[dict]) -> list[dict]:
    acc = defaultdict(lambda: {"total": Decimal(0), "shared": Decimal(0), "a": Decimal(0), "b": Decimal(0),
                               "credit_a": Decimal(0), "credit_b": Decimal(0)})
    for e in entries:
        m = acc[e["date"]]
        if e["kind"] == "bill":
            s, a, b = split_cost(e["amount"], e["split"], None)
            m["total"] += e["amount"]
            m["shared"] += s
            m["a"] += a
            m["b"] += b
        else:
            m["credit_" + e["contributor"]] += e["amount"]
    out = []
    for d in sorted(acc):
        m = acc[d]
        a, b = _shares(m["shared"], m["a"], m["b"])
        out.append({"month": d.strftime("%Y-%m"), "total": f(m["total"]), "share_a": f(a), "share_b": f(b),
                    "credit_a": f(m["credit_a"]), "credit_b": f(m["credit_b"])})
    return out


def commit(db: Session, parsed: dict) -> int:
    from .grid import ledger_account
    acct = ledger_account(db)
    # Re-importing the same months replaces them rather than doubling them; other months are kept,
    # so several yearly sheets can be imported one after another.
    if parsed.get("range"):
        first, last = parsed["range"]
        db.execute(delete(Transaction).where(Transaction.account_id == acct.id, Transaction.source.in_(("import", "grid")),
                                             Transaction.posted >= first, Transaction.posted < add_months(last, 1)))
    n = 0
    for e in parsed["entries"]:
        cat = category_by_name(db, "house", e["category"])
        amount = -e["amount"] if e["kind"] == "bill" else e["amount"]
        db.add(Transaction(account_id=acct.id, posted=e["date"], amount=amount, description=e["label"].title(),
                           payee=e["category"], category_id=cat.id if cat else None, category_manual=True,
                           split=e["split"], contributor=e["contributor"], source="import"))
        n += 1
    db.commit()
    return n
