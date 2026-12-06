"""Budget plans: monthly amounts from a spreadsheet (CSV) or an advisor's budget PDF, in stages that take over
your personal budgets on their start month. E.g. "Car Loan Payoff" from June 2026, then "Student Loan Payoff"
from January 2028: on Jan 1 2028 the budgets switch by themselves.
"""
import csv
import io
import json
import re
import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import settings_store
from .access import owner
from .models import Budget, Category

MONTHS = {m: i for i, m in enumerate(["january", "february", "march", "april", "may", "june", "july", "august",
                                      "september", "october", "november", "december"], 1)}

# Every line an Edward Jones budget can have that's a leaf (not a group subtotal), and where it goes by default.
# "skip" = not a spending budget (income, paying down a card, savings that leave by transfer or payroll).
KNOWN: list[tuple[str, str]] = [
    ("Paychecks/Salary", "skip"), ("Rent", "Housing (to House)"), ("Mortgage", "Housing (to House)"),
    ("Utilities", "Housing (to House)"), ("Cable/Satellite Services", "Housing (to House)"),
    ("Groceries", "Groceries"), ("Restaurants/Dining", "Dining"),
    ("Gasoline/Fuel", "Gas & auto"), ("Automotive Expenses", "Gas & auto"), ("Public Transportation", "Gas & auto"),
    ("Clothing/Shoes", "Shopping"), ("Personal Care", "Personal care"), ("Telephone Services", "new:Phone"),
    ("Hobbies/Entertainment", "Entertainment"), ("Dues and Subscriptions", "Subscriptions"), ("Travel", "Travel"),
    ("Gifts", "Gifts"), ("Charitable Giving", "Gifts"), ("Education", "Education"), ("Medical", "Health"),
    ("Homeowners/Renters Insurance", "Insurance"), ("Auto Insurance", "Insurance"), ("Health Insurance", "Insurance"),
    ("Life Insurance", "Insurance"), ("Student Loan(s)", "Loan payments"), ("Car Loan", "Car payment"),
    ("Credit card paydown", "skip"), ("Taxable", "skip"), ("Roth Retirement Contributions", "skip"),
    ("Emergency Fund / Miscellaneous", "skip"), ("Health Savings Account", "skip"),
]
NOISE = {"income", "expenses", "savings", "your budget", "money available", "budget", "important disclosures", "important!"}
LEAF = re.compile(r"^(.*?)\s*\$([\d,]+(?:\.\d+)?)\s*/\s*mo\s+\$[\d,.]+\s*/\s*yr\s*$")
GROUP = re.compile(r"\$[\d,.]+\s*/\s*yr\s*\$[\d,.]+\s*/\s*mo")


def _squash(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def _canonical(raw: str) -> str:
    """Match a (possibly wrapped) label to a known line, e.g. 'Miscellaneous Roth Retirement Contributions'."""
    sq = _squash(raw)
    best = None
    for name, _ in KNOWN:
        k = _squash(name)
        if k and k in sq and (best is None or len(k) > len(_squash(best))):
            best = name
    if best is None:  # wrapped label where only the start is printed on the line with the amount
        for name, _ in KNOWN:
            if _squash(name).startswith(sq) and len(sq) >= 6:
                return name
    return best or raw.strip()


def parse_edward_jones(text: str, filename: str = "") -> dict:
    name_m = re.search(r"Budget Name:\s*(.+)", text)
    name = name_m.group(1).strip() if name_m else re.sub(r"\.pdf$", "", filename, flags=re.I)
    starts = None
    for src in (name, filename):
        m = re.search(r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{4})", src or "", re.I)
        if m:
            starts = f"{int(m.group(2)):04d}-{MONTHS[m.group(1).lower()]:02d}"
            break
    lines, seen, buf = [], set(), []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if GROUP.search(line):
            buf = []
            continue
        m = LEAF.match(line)
        if m:
            label = _canonical(" ".join(buf + [m.group(1)]).strip())
            buf = []
            if label and label not in seen:
                seen.add(label)
                lines.append({"label": label, "amount": float(m.group(2).replace(",", ""))})
            continue
        if "$" in line or re.search(r"\d{2}/\d{2}/\d{4}|Page \d|Disclosures|methodology|per month", line, re.I) \
                or line.lower() in NOISE or len(line) > 40:
            buf = []
        else:
            buf.append(line)
    income = sum(ln["amount"] for ln in lines if ln["label"] == "Paychecks/Salary")
    return {"name": name, "starts": starts, "lines": lines, "income": income, "source": "Edward Jones"}


# ---------------------------------------------------------------- CSV plans (any source)

CSV_TEMPLATE = (
    "plan,starts,line,monthly\n"
    "Pay off the car,2026-06,Groceries,450\n"
    "Pay off the car,2026-06,Dining,150\n"
    "Pay off the car,2026-06,Gas & auto,180\n"
    "Pay off the car,2026-06,Subscriptions,40\n"
    "Pay off the car,2026-06,Paychecks/Salary,4200\n"
    "After the car,2027-03,Groceries,450\n"
    "After the car,2027-03,Dining,220\n"
    "After the car,2027-03,Travel,200\n"
)

_COLS = {
    "line": ("line", "category", "item", "name", "budget", "description"),
    "amount": ("monthly", "amount", "per month", "permonth", "month", "monthly amount", "value"),
    "plan": ("plan", "stage", "plan name"),
    "starts": ("starts", "start", "start month", "from", "begins"),
}


def _month(raw: str) -> str | None:
    raw = (raw or "").strip()
    m = re.match(r"^(\d{4})-(\d{1,2})", raw)
    if m:
        return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}"
    m = re.match(r"^(\d{1,2})/(\d{4})$", raw)
    if m:
        return f"{int(m.group(2)):04d}-{int(m.group(1)):02d}"
    m = re.search(r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{4})",
                  raw, re.I)
    return f"{int(m.group(2)):04d}-{MONTHS[m.group(1).lower()]:02d}" if m else None


def _money(raw: str) -> float | None:
    cleaned = re.sub(r"[^\d.\-]", "", raw or "")
    try:
        return round(float(cleaned), 2) if cleaned not in ("", "-", ".") else None
    except ValueError:
        return None


def parse_csv(text: str, filename: str = "") -> list[dict]:
    """A plan from a spreadsheet: a 'line' (or 'category') column and a 'monthly' (or 'amount') column.
    Optional 'plan' and 'starts' (YYYY-MM) columns put several stages in one file; otherwise the file is one
    stage, named after the file, starting in a month named in the file name (e.g. 'Budget June 2026.csv')."""
    text = text.lstrip("\ufeff")
    try:
        dialect = csv.Sniffer().sniff(text[:2048], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    rows = [r for r in rows if any(c.strip() for c in r)]
    if not rows:
        return []
    header = [re.sub(r"\s+", " ", c.strip().lower()) for c in rows[0]]
    idx = {k: next((i for i, h in enumerate(header) if h in names), None) for k, names in _COLS.items()}
    body = rows[1:]
    if idx["line"] is None or idx["amount"] is None:  # no header row: assume "line, amount"
        idx = {"line": 0, "amount": 1, "plan": None, "starts": None}
        body = rows
    base = re.sub(r"\.(csv|tsv|txt)$", "", filename, flags=re.I) or "My plan"
    stages: dict[tuple[str, str | None], dict] = {}
    for r in body:
        def col(k: str, r: list[str] = r) -> str:
            i = idx[k]
            return r[i].strip() if i is not None and i < len(r) else ""
        label, amount = col("line"), _money(col("amount"))
        if not label or amount is None:
            continue
        name = col("plan") or base
        starts = _month(col("starts")) or _month(name) or _month(filename)
        st = stages.setdefault((name, starts), {"name": name, "starts": starts, "lines": [], "income": 0.0,
                                                "source": "CSV"})
        if _squash(label) in {"paycheckssalary", "income", "salary", "paycheck", "paychecks", "takehomepay"}:
            st["income"] += amount
            label = "Paychecks/Salary"
        st["lines"].append({"label": label, "amount": amount})
    return list(stages.values())


def read_file(data: bytes, filename: str, pdf_text) -> list[dict]:
    """Turn one uploaded file into plan stages (a CSV can hold several; a PDF is one)."""
    if data[:5] == b"%PDF-":
        p = parse_edward_jones(pdf_text(data), filename)
        return [p] if p["lines"] else []
    text = data.decode("utf-8-sig", "ignore")
    return parse_csv(text, filename)


def _my_categories(db: Session) -> list[Category]:
    return list(db.scalars(select(Category).where(Category.book == "personal", Category.kind == "expense",
                                                  or_(Category.owner_id == owner(), Category.owner_id.is_(None)))
                           .order_by(Category.name)))


def default_mapping(db: Session, lines: list[dict]) -> list[dict]:
    """Point each plan line at one of your categories ('new:Name' to make one, 'skip' to leave it out)."""
    cats = {c.name.lower(): c for c in _my_categories(db)}
    out = []
    for ln in lines:
        target = dict(KNOWN).get(ln["label"])
        if target is None:  # an unknown line: try a category with a similar name
            hit = next((c for n, c in cats.items() if n in ln["label"].lower() or ln["label"].lower() in n), None)
            target = hit.name if hit else "skip"
        if target.startswith("new:"):
            existing = cats.get(target[4:].lower())
            out.append({**ln, "map": f"cat:{existing.id}" if existing else target})
        elif target == "skip":
            out.append({**ln, "map": "skip"})
        else:
            c = cats.get(target.lower())
            out.append({**ln, "map": f"cat:{c.id}" if c else f"new:{target}"})
    return out


# ---------------------------------------------------------------- stored plan

def get_plan(db: Session) -> dict:
    try:
        plan = json.loads(settings_store.get(db, "budget_plan", "") or "{}")
    except ValueError:
        plan = {}
    plan.setdefault("stages", [])
    plan.setdefault("active", None)
    plan.setdefault("managed", [])
    return plan


def _put(db: Session, plan: dict) -> None:
    settings_store.put(db, "budget_plan", json.dumps(plan))


def current_stage(plan: dict, today: date) -> dict | None:
    ym = today.isoformat()[:7]
    live = [s for s in plan["stages"] if s.get("starts") and s["starts"] <= ym]
    return max(live, key=lambda s: s["starts"]) if live else None


def save_plan(db: Session, stages: list[dict]) -> dict:
    """Save confirmed stages, making any new categories, then put the current stage's amounts in place."""
    from .seed import default_group

    mine = {c.id: c for c in _my_categories(db)}
    by_name = {c.name.lower(): c for c in mine.values()}
    clean = []
    for st in stages:
        if not re.fullmatch(r"\d{4}-\d{2}", str(st.get("starts") or "")):
            raise ValueError(f"Pick a start month for {st.get('name') or 'each plan'}")
        lines = []
        for ln in st.get("lines", []):
            m = str(ln.get("map") or "skip")
            amt = round(float(ln.get("amount") or 0), 2)
            cid = None
            if m.startswith("cat:") and int(m[4:]) in mine:
                cid = int(m[4:])
            elif m.startswith("new:") and m[4:].strip():
                nm = m[4:].strip()[:80]
                c = by_name.get(nm.lower())
                if c is None:
                    c = Category(book="personal", owner_id=owner(), name=nm, kind="expense", color="#4EB4FF",
                                 group_name=default_group(nm, "expense"))
                    db.add(c)
                    db.flush()
                    mine[c.id], by_name[nm.lower()] = c, c
                cid = c.id
            lines.append({"label": str(ln.get("label"))[:80], "amount": amt, "map": f"cat:{cid}" if cid else "skip"})
        clean.append({"id": st.get("id") or uuid.uuid4().hex[:10], "name": str(st.get("name") or "Budget plan")[:120],
                      "starts": st["starts"], "source": st.get("source") or "Edward Jones",
                      "income": float(st.get("income") or 0), "lines": lines})
    plan = get_plan(db)
    managed = set(plan["managed"])
    for st in clean:
        managed |= {int(ln["map"][4:]) for ln in st["lines"] if ln["map"].startswith("cat:")}
    plan.update({"stages": sorted(clean, key=lambda s: s["starts"]), "managed": sorted(managed), "active": None})
    _put(db, plan)
    db.commit()
    apply(db, force=True)
    return get_plan(db)


def stage_totals(stage: dict) -> dict[int, float]:
    tot: dict[int, float] = {}
    for ln in stage["lines"]:
        if ln["map"].startswith("cat:") and ln["amount"] > 0:
            cid = int(ln["map"][4:])
            tot[cid] = round(tot.get(cid, 0) + ln["amount"], 2)
    return tot


def apply(db: Session, today: date | None = None, force: bool = False, client=None) -> str | None:
    """Make your personal budgets match the plan stage for this month. Returns the stage name if it switched."""
    today = today or date.today()
    plan = get_plan(db)
    st = current_stage(plan, today)
    if st is None or (st["id"] == plan["active"] and not force):
        return None
    totals = stage_totals(st)
    mine = {b.category_id: b for b in db.scalars(select(Budget).where(Budget.book == "personal", Budget.owner_id == owner(),
                                                                       Budget.category_id.is_not(None)))}
    for cid in set(plan["managed"]) | set(totals):
        b = mine.get(cid)
        if cid in totals:
            if b is None:
                db.add(Budget(book="personal", owner_id=owner(), category_id=cid, amount=Decimal(str(totals[cid])), warn_pct=80))
            elif Decimal(b.amount) != Decimal(str(totals[cid])):
                from .budgets import changed_amount
                old = Decimal(b.amount)
                b.amount = Decimal(str(totals[cid]))
                db.flush()
                changed_amount(db, b, old, today)
        elif b is not None:
            db.delete(b)  # the plan budgeted it before, and this stage doesn't
    switched = plan["active"] is not None and plan["active"] != st["id"]
    plan["active"] = st["id"]
    _put(db, plan)
    db.commit()
    if switched and not force:
        from .notify import notify
        notify(db, f"budget-stage:{st['id']}", f"Budgets switched to {st['name']}",
               f"Your monthly budgets now follow the {st['name']} plan.", "/budgets", "budget", "budget", 2, client=client)
    return st["name"]


def clear(db: Session) -> None:
    """Stop following the plan. Your budgets stay as they are now."""
    settings_store.put(db, "budget_plan", "")
    db.commit()


def summary(db: Session, today: date | None = None) -> dict:
    today = today or date.today()
    plan = get_plan(db)
    cats = {c.id: c.name for c in _my_categories(db)}
    cur = current_stage(plan, today)
    stages = []
    for st in plan["stages"]:
        totals = stage_totals(st)
        stages.append({**st, "state": "active" if cur and st["id"] == cur["id"] else ("upcoming" if st["starts"] > today.isoformat()[:7] else "past"),
                       "budgeted": round(sum(totals.values()), 2),
                       "totals": [{"category_id": cid, "name": cats.get(cid, "?"), "amount": amt} for cid, amt in sorted(totals.items(), key=lambda x: -x[1])]})
    return {"stages": stages, "active": cur["id"] if cur else None,
            "categories": [{"id": cid, "name": nm} for cid, nm in sorted(cats.items(), key=lambda x: x[1])]}
