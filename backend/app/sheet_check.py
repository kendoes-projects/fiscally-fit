"""Double-count check for the House spreadsheet.

Looks at every cell (category x month) and flags the ways a bill gets counted twice:
  duplicate   - the same charge twice (same amount within a few days: bank + CSV copy, or two accounts)
  typed_bank  - an old typed-in / imported spreadsheet value sitting next to the bank charge for the same bill
  two_bills   - a once-a-month bill with two payments in one month (usually last month's paid late, or early)
  spike       - a cell far above that bill's normal month (shown for a look, no automatic fix)

Each finding carries the fix it suggests. The bigger model can then read the findings plus the sheet's
month-by-month table and give a verdict on each one (and point out anything the rules missed)."""
import json
import statistics
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy.orm import Session

from . import ai, settings_store
from .billing_month import LEDGER_SOURCES, house_txs, month_of
from .datefmt import md
from .models import BANK_SOURCES, Transaction
from .stats import add_months

OK_KEY = "sheet_check_ok"      # findings marked "this is fine"
AI_KEY = "sheet_check_ai"      # last model verdicts


def _money(x) -> str:
    return f"${abs(Decimal(x)):,.2f}"


def _row(t: Transaction) -> dict:
    return {"id": t.id, "posted": t.posted.isoformat(), "amount": float(-t.amount), "payee": t.payee or t.description or "",
            "account": t.account.name if t.account else "", "source": t.source or "",
            "typed": t.source in LEDGER_SOURCES, "adjustment": (t.description or "") == "Spreadsheet adjustment"}


def _ok(db: Session) -> set[str]:
    try:
        return set(json.loads(settings_store.get(db, OK_KEY) or "[]"))
    except ValueError:
        return set()


def check(db: Session, year: int, include_ok: bool = False) -> dict:
    start, end = date(year, 1, 1), date(year + 1, 1, 1)
    # a little history before the year so "normal month" and "once a month" have something to go on
    txs = [t for t in house_txs(db, add_months(start, -6), end) if t.category is not None and t.amount < 0
           and t.category.kind != "contribution"]
    cells: dict[tuple[int, date], list[Transaction]] = defaultdict(list)
    for t in txs:
        cells[(t.category_id, month_of(t))].append(t)
    by_cat: dict[int, dict[date, list[Transaction]]] = defaultdict(dict)
    for (cid, m), rows in cells.items():
        by_cat[cid][m] = rows

    findings: list[dict] = []
    ok = _ok(db)

    def add(f: dict):
        f["id"] = f"{f['kind']}:{f['category_id']}:{f['month']}:" + ",".join(str(i) for i in sorted(r["id"] for r in f["rows"]))
        f["dismissed"] = f["id"] in ok
        if include_ok or not f["dismissed"]:
            findings.append(f)

    for cid, months in by_cat.items():
        bank_counts = [sum(1 for t in rows if t.source not in LEDGER_SOURCES) for rows in months.values()]
        monthly = len(months) >= 3 and statistics.median(bank_counts) <= 1  # normally one payment a month
        totals = {m: sum((-t.amount for t in rows), Decimal(0)) for m, rows in months.items()}
        for m, rows in sorted(months.items()):
            if not (start <= m < end):
                continue
            cat = rows[0].category
            base = {"category_id": cid, "category": cat.name, "month": m.strftime("%Y-%m"),
                    "month_label": m.strftime("%b %Y"), "early_days": cat.early_days}
            bank = sorted((t for t in rows if t.source not in LEDGER_SOURCES), key=lambda t: t.posted)
            typed = [t for t in rows if t.source in LEDGER_SOURCES and (t.description or "") != "Spreadsheet adjustment"]
            used: set[int] = set()
            # 1. the same charge twice
            for i, a in enumerate(bank):
                for b in bank[i + 1:]:
                    if a.id in used or b.id in used:
                        continue
                    if abs(a.amount - b.amount) <= Decimal("0.01") and abs((a.posted - b.posted).days) <= 5:
                        keep, hide = (a, b) if (a.source in BANK_SOURCES) >= (b.source in BANK_SOURCES) else (b, a)
                        used |= {a.id, b.id}
                        add({**base, "kind": "duplicate", "rows": [_row(keep), _row(hide)],
                             "extra": float(-hide.amount),
                             "why": f"{_money(a.amount)} shows up twice ({md(a.posted)} and {md(b.posted)}"
                                    + (f", {a.account.name} and {b.account.name}" if a.account_id != b.account_id else "") + ").",
                             "alts": [], "fix": {"action": "hide", "hide_id": hide.id, "keep_id": keep.id,
                                     "label": f"Hide the copy from {md(hide.posted)}"}})
            # 2. an old typed / imported value next to the bank charge
            left = [t for t in bank if t.id not in used]
            if typed and left:
                tsum = sum((-t.amount for t in typed), Decimal(0))
                add({**base, "kind": "typed_bank", "rows": [_row(t) for t in typed + left], "extra": float(tsum),
                     "why": f"The bank paid {_money(sum((t.amount for t in left), Decimal(0)))} and there's also "
                            f"{_money(tsum)} typed in or imported from the old spreadsheet for the same month.",
                     "alts": [], "fix": {"action": "delete", "ids": [t.id for t in typed],
                             "label": f"Remove the typed-in {_money(tsum)}"}})
            # 3. a once-a-month bill paid twice in one month
            if monthly and len(left) >= 2:
                early = left[0]
                prev = add_months(m, -1)
                prev_has = any(t.source not in LEDGER_SOURCES for t in months.get(prev, []))
                nxt = add_months(m, 1)
                late = left[-1]
                next_has = any(t.source not in LEDGER_SOURCES for t in months.get(nxt, []))
                pin_early = {"action": "pin", "tx_id": early.id, "month": prev.strftime("%Y-%m"),
                             "label": f"Count the {md(early.posted)} payment for {prev:%B}"}
                pin_late = {"action": "pin", "tx_id": late.id, "month": nxt.strftime("%Y-%m"),
                            "label": f"Count the {md(late.posted)} payment for {nxt:%B}"}
                options = []
                if early.posted.day <= 10:
                    options.append(pin_early)
                if late.posted.day >= 18:
                    options.append(pin_late)
                # the month next door with no payment is the likely home of the extra one
                if prev_has and not next_has:
                    options.reverse()
                if not cat.early_days and early.posted.day <= 10:
                    options.append({"action": "early", "category_id": cid, "days": max(5, early.posted.day),
                                    "label": f"Always count {cat.name} paid on the 1st–{max(5, early.posted.day)}th for the month before"})
                add({**base, "kind": "two_bills", "rows": [_row(t) for t in left], "extra": float(-left[0].amount),
                     "why": f"{cat.name} is usually paid once a month, but {m:%B} has {len(left)} payments "
                            f"({', '.join(f'{md(t.posted)} {_money(t.amount)}' for t in left)})."
                            + ("" if prev_has else f" {prev:%B} has none.") + ("" if next_has or nxt >= end else f" {nxt:%B} has none."),
                     "fix": options[0] if options else None, "alts": options[1:]})
            # 4. far above normal
            others = [v for k, v in totals.items() if k != m]
            if len(others) >= 3 and not any(f["category_id"] == cid and f["month"] == base["month"] for f in findings):
                med = statistics.median(others)
                if med > 0 and totals[m] >= med * Decimal("1.8") and totals[m] - med >= 40:
                    add({**base, "kind": "spike", "rows": [_row(t) for t in rows], "extra": float(totals[m] - med),
                         "why": f"{_money(totals[m])} is about {totals[m] / med:.1f}x a normal {cat.name} month ({_money(med)}).",
                         "fix": None, "alts": []})
    order = {"duplicate": 0, "typed_bank": 1, "two_bills": 2, "spike": 3}
    findings.sort(key=lambda f: (order[f["kind"]], f["month"], f["category"]))
    ai_last = None
    try:
        ai_last = json.loads(settings_store.get(db, AI_KEY) or "null")
    except ValueError:
        pass
    if ai_last and ai_last.get("year") != year:
        ai_last = None
    return {"year": year, "findings": findings, "possible_extra": round(sum(f["extra"] for f in findings
                                                                              if f["kind"] != "spike" and not f["dismissed"]), 2),
            "dismissed": len([i for i in ok if i]), "ai": ai_last}


def apply(db: Session, fix: dict) -> str:
    from .duplicates import mark_duplicate
    from .grid import ledger_account

    def house(tid: int) -> Transaction:
        t = db.get(Transaction, int(tid))
        if t is None or t.account is None or t.account.book != "house":
            raise ValueError("That isn't a House transaction")
        return t

    a = fix.get("action")
    if a == "hide":
        house(fix["hide_id"])
        house(fix["keep_id"])
        mark_duplicate(db, int(fix["hide_id"]), int(fix["keep_id"]))
        return "Hid the copy. It's on the Duplicates page if you need it back."
    if a == "delete":
        ledger = ledger_account(db)
        n = 0
        for tid in fix.get("ids") or []:
            t = house(tid)
            if t.source in LEDGER_SOURCES and (t.account_id == ledger.id or t.account.is_manual):
                db.delete(t)
                n += 1
        db.commit()
        return f"Removed {n} typed-in row{'s' if n != 1 else ''}."
    if a == "pin":
        t = house(fix["tx_id"])
        y, m = map(int, str(fix["month"]).split("-")[:2])
        t.for_month = date(y, m, 1)
        db.commit()
        return f"That payment now counts for {date(y, m, 1):%B %Y}."
    if a == "early":
        from .models import Category
        c = db.get(Category, int(fix["category_id"]))
        if c is None or c.book != "house":
            raise ValueError("Unknown category")
        c.early_days = max(1, min(int(fix.get("days") or 5), 15))
        db.commit()
        return f"{c.name} paid on the 1st–{c.early_days}th now counts for the month before."
    raise ValueError("Unknown fix")


def dismiss(db: Session, fid: str, undo: bool = False) -> None:
    ok = _ok(db)
    (ok.discard if undo else ok.add)(fid)
    settings_store.put(db, OK_KEY, json.dumps(sorted(ok)))
    db.commit()


SYSTEM = """You check a shared household bills spreadsheet for double counting. Two housemates split these bills,
so a bill counted twice makes someone pay too much. Each row of the sheet is a bill category, each column a month.
A bill is counted in the month it is FOR, which is usually the month it was paid, but a utility paid on the 1st-5th is
often last month's bill paid late.

You get (1) the month-by-month table (total and the individual payments per cell) and (2) the findings an automatic
check made. For every finding decide: "double" (really counted twice - fix it), "fine" (legitimately two charges, e.g.
two different bills, a deposit, a real price jump) or "unsure". Keep reasons to one plain sentence, specific to the
numbers. Then list anything else that looks double-counted or missing that the check did not flag (a month with no
bill between normal months next to a month with two is a strong sign of a payment in the wrong month).
Be conservative: only say "double" when the numbers support it."""

SCHEMA = {"type": "object", "properties": {
    "summary": {"type": "string", "description": "2-3 sentences: how clean the sheet is and the biggest problem"},
    "verdicts": {"type": "array", "items": {"type": "object", "properties": {
        "id": {"type": "string", "description": "the finding's id, copied exactly"},
        "verdict": {"type": "string", "enum": ["double", "fine", "unsure"]},
        "reason": {"type": "string"}}, "required": ["id", "verdict", "reason"]}},
    "missed": {"type": "array", "items": {"type": "object", "properties": {
        "category": {"type": "string"}, "month": {"type": "string", "description": "YYYY-MM"},
        "reason": {"type": "string"}}, "required": ["category", "month", "reason"]}}},
    "required": ["summary", "verdicts", "missed"]}


def ask_model(db: Session, year: int) -> dict:
    cfg = ai.cloud_settings(db)
    if not cfg["ready"]:
        raise ai.AIError("The bigger model isn't set up. Add a provider, API key and model in Settings → AI.")
    res = check(db, year, include_ok=True)
    start, end = date(year, 1, 1), date(year + 1, 1, 1)
    table: dict[str, dict[str, list]] = defaultdict(lambda: defaultdict(list))
    for t in house_txs(db, add_months(start, -2), end):
        if t.category is None or t.amount >= 0 or t.category.kind == "contribution":
            continue
        tag = "typed" if t.source in LEDGER_SOURCES else (t.account.name if t.account else "bank")
        table[t.category.name][month_of(t).strftime("%Y-%m")].append(
            f"{t.posted:%m-%d} ${-t.amount:.2f} {tag}" + (" (pinned)" if t.for_month else ""))
    lines = []
    for cat in sorted(table):
        lines.append(f"## {cat}")
        for m in sorted(table[cat]):
            lines.append(f"{m}: " + "; ".join(table[cat][m]))
    found = [{"id": f["id"], "kind": f["kind"], "category": f["category"], "month": f["month"], "why": f["why"],
              "suggested_fix": (f["fix"] or {}).get("label"), "marked_fine_by_user": f["dismissed"]} for f in res["findings"]]
    user = ("SHEET (category, then month: payments as posted-date amount account)\n" + "\n".join(lines)
            + "\n\nFINDINGS\n" + json.dumps(found, indent=1))
    raw = ai.cloud_chat(db, SYSTEM, user, SCHEMA, timeout=240)
    try:
        out = json.loads(raw)
    except ValueError as exc:
        raise ai.AIError("The model's answer couldn't be read. Try again.") from exc
    ids = {f["id"] for f in res["findings"]}
    report = {"year": year, "model": cfg["model"], "made": datetime.now().isoformat(timespec="minutes"),
              "summary": out.get("summary") or "",
              "verdicts": {v["id"]: {"verdict": v.get("verdict"), "reason": v.get("reason")}
                           for v in out.get("verdicts") or [] if v.get("id") in ids},
              "missed": out.get("missed") or []}
    settings_store.put(db, AI_KEY, json.dumps(report))
    db.commit()
    return report
