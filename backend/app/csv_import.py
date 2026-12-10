"""Import transactions from a CSV export (any bank, card or finance app).

Reads the file, works out which column is which, and previews it. On import, categories that came with the file
are mapped to yours and count as your own history; everything else is sorted the same way a bank sync is
(your rules, then how you've sorted that place before, then the local model if you want).
"""
import csv
import io
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from .access import account_clause, category_clause, owner
from .models import BANK_SOURCES, Account, Category, Transaction
from .rules import clean_payee

MAX_BYTES = 12 * 1024 * 1024
MAX_ROWS = 50000

ROLES = {
    "date": ["transaction date", "trans date", "trans. date", "date", "posted date", "post date", "posting date", "booking date"],
    "description": ["original description", "description", "transaction description", "details", "memo", "name",
                    "merchant", "payee", "transaction", "narrative"],
    "payee": ["payee", "merchant", "merchant name", "name", "counterparty", "opposing account"],
    "amount": ["amount", "transaction amount", "amount (usd)", "amount usd", "value", "net amount"],
    "debit": ["debit", "debits", "withdrawal", "withdrawals", "money out", "outflow", "paid out", "debit amount"],
    "credit": ["credit", "credits", "deposit", "deposits", "money in", "inflow", "paid in", "credit amount"],
    "category": ["category", "category name", "categories", "budget category"],
    "account": ["account", "account name", "source account", "account #", "card"],
    "type": ["transaction type", "type", "debit/credit", "cr/dr"],
    "notes": ["notes", "note", "memo", "comment", "comments", "tags"],
}
DATE_FORMATS = ["%m/%d/%Y", "%m/%d/%y", "%Y-%m-%d", "%Y/%m/%d", "%m-%d-%Y", "%m-%d-%y", "%d/%m/%Y", "%d.%m.%Y",
                "%b %d, %Y", "%d %b %Y", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%m/%d/%Y %H:%M", "%Y%m%d"]


def decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "ignore")


def _rows(text: str) -> list[list[str]]:
    sample = text[:8192]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    return [r for r in csv.reader(io.StringIO(text), dialect) if any(c.strip() for c in r)]


def _norm(h: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[_*]", " ", h.strip().lower())).strip()


def parse_amount(raw: str) -> Decimal | None:
    s = (raw or "").strip()
    if not s or s in ("-", "—", "--"):
        return None
    neg = s.startswith("(") and s.endswith(")") or s.endswith("-") or s.startswith("-") or " dr" in s.lower()
    s = re.sub(r"[^\d.,]", "", s)
    if s.count(",") and s.count(".") == 0 and re.search(r",\d{2}$", s):
        s = s.replace(".", "").replace(",", ".")  # 1234,56
    s = s.replace(",", "")
    try:
        v = Decimal(s)
    except InvalidOperation:
        return None
    return -v if neg else v


def _find_header(rows: list[list[str]]) -> int:
    for i, r in enumerate(rows[:30]):
        cells = [_norm(c) for c in r]
        has_date = any("date" in c for c in cells)
        has_money = any(any(k in c for k in ("amount", "debit", "credit", "withdrawal", "deposit", "value")) for c in cells)
        if has_date and has_money and len(r) >= 3:
            return i
    return 0


def guess_columns(header: list[str]) -> dict[str, int | None]:
    cells = [_norm(h) for h in header]
    used: set[int] = set()
    out: dict[str, int | None] = {}
    for role in ("date", "amount", "debit", "credit", "category", "account", "type", "payee", "description", "notes"):
        idx = None
        for want in ROLES[role]:
            for i, c in enumerate(cells):
                if i in used:
                    continue
                if c == want or (role not in ("type", "account", "payee") and len(want) > 4 and want in c):
                    idx = i
                    break
            if idx is not None:
                break
        if role == "type" and idx is not None and "category" in cells[idx]:
            idx = None
        out[role] = idx
        if idx is not None and role != "payee":
            used.add(idx)
    if out.get("payee") is not None and out["payee"] == out.get("description"):
        out["payee"] = None
    if out.get("payee") is not None:
        used.add(out["payee"])
    if out["description"] is None and out.get("payee") is not None:
        out["description"], out["payee"] = out["payee"], None
    return out


def _date_format(values: list[str]) -> str | None:
    vals = [v.strip() for v in values if v.strip()][:400]
    for fmt in DATE_FORMATS:
        ok = 0
        for v in vals:
            try:
                datetime.strptime(v[:len(datetime(2026, 12, 31, 23, 59, 59).strftime(fmt))].strip() if "T" in fmt or "%H" in fmt else v, fmt)
                ok += 1
            except ValueError:
                pass
        if vals and ok >= 0.95 * len(vals):
            return fmt
    return None


def _parse_date(v: str, fmt: str) -> date | None:
    v = v.strip()
    try:
        return datetime.strptime(v, fmt).date()
    except ValueError:
        try:
            return datetime.strptime(v[:19], fmt).date()
        except ValueError:
            return None


def _cell(r: list[str], i: int | None) -> str:
    return r[i].strip() if i is not None and i < len(r) else ""


PRESETS = {
    # name: (columns that identify it, column picks by header name, charges are positive?)
    "Rocket Money": ({"original date", "account type", "institution name", "custom name", "ignored from"},
                     {"date": "date", "description": "description", "payee": "name", "amount": "amount", "category": "category",
                      "account": "account name", "notes": "note"}, True),
    "Mint": ({"original description", "transaction type", "account name", "labels"},
             {"date": "date", "description": "original description", "payee": "description", "amount": "amount",
              "type": "transaction type", "category": "category", "account": "account name", "notes": "notes"}, False),
    "Monarch": ({"merchant", "original statement", "account", "tags"},
                {"date": "date", "description": "original statement", "payee": "merchant", "amount": "amount",
                 "category": "category", "account": "account", "notes": "notes"}, False),
    "Copilot": ({"name", "amount", "status", "category", "parent category", "excluded"},
                {"date": "date", "description": "name", "amount": "amount", "category": "category", "account": "account",
                 "notes": "note"}, True),
}


def detect_preset(header: list[str]) -> tuple[str | None, dict, bool | None]:
    cells = [_norm(h) for h in header]
    for name, (sig, picks, charges_positive) in PRESETS.items():
        if sig <= set(cells):
            return name, {role: cells.index(col) for role, col in picks.items() if col in cells}, charges_positive
    return None, {}, None


def read(text: str, cols: dict | None = None, flip: bool | None = None, date_fmt: str | None = None) -> dict:
    """Parse the file with the given (or guessed) columns. Amounts come out negative for money out."""
    rows = _rows(text)
    if not rows:
        raise ValueError("That file is empty")
    h = _find_header(rows)
    header = rows[h]
    body = rows[h + 1:h + 1 + MAX_ROWS]
    preset, preset_cols, charges_positive = detect_preset(header)
    guessed = {**guess_columns(header), **preset_cols}
    if preset and flip is None:
        flip = charges_positive
    hn = [_norm(x) for x in header]
    extra = {k: (hn.index(k) if k in hn else None) for k in ("custom name", "institution name", "account number",
                                                             "account type", "ignored from", "excluded", "hide from budget")}
    cols = {**guessed, **{k: (int(v) if v not in (None, "", -1, "-1") else None) for k, v in (cols or {}).items()}}
    if cols.get("date") is None:
        raise ValueError("Couldn't find a date column. Pick it below.")
    if cols.get("amount") is None and cols.get("debit") is None and cols.get("credit") is None:
        raise ValueError("Couldn't find an amount column. Pick it below.")
    fmt = date_fmt or _date_format([_cell(r, cols["date"]) for r in body])
    if not fmt:
        raise ValueError("Couldn't read the dates in that column.")

    parsed, skipped = [], 0
    for r in body:
        d = _parse_date(_cell(r, cols["date"]), fmt)
        if cols.get("amount") is not None:
            amt = parse_amount(_cell(r, cols["amount"]))
            t = _cell(r, cols.get("type")).lower()
            if amt is not None and t in ("debit", "dr", "withdrawal", "sale", "purchase") and amt > 0:
                amt = -amt  # Mint-style: positive amounts plus a debit/credit column
        else:
            de, cr = parse_amount(_cell(r, cols.get("debit"))), parse_amount(_cell(r, cols.get("credit")))
            amt = None if de is None and cr is None else (cr or Decimal(0)) - abs(de or Decimal(0))
        desc = _cell(r, cols.get("description")) or _cell(r, cols.get("payee"))
        if d is None or amt is None or not desc:
            skipped += 1
            continue
        acct = _cell(r, cols.get("account"))
        last4 = re.sub(r"\D", "", _cell(r, extra["account number"]))[-4:]
        inst = _cell(r, extra["institution name"])
        ignored = _cell(r, extra["ignored from"]).lower() == "everything" or _cell(r, extra["excluded"]).lower() in ("true", "yes") \
            or _cell(r, extra["hide from budget"]).lower() in ("true", "yes")
        parsed.append({"date": d, "amount": amt, "description": desc[:500],
                       "payee": (_cell(r, extra["custom name"]) or _cell(r, cols.get("payee")))[:255] or clean_payee(desc),
                       "category": _cell(r, cols.get("category")).strip()[:80],
                       "account": (f"{acct} ••{last4}" if acct and last4 else acct)[:120],
                       "account_name": acct, "institution": inst, "last4": last4,
                       "account_type": _cell(r, extra["account type"]).lower(), "ignored": ignored,
                       "notes": _cell(r, cols.get("notes"))[:500] if cols.get("notes") not in (cols.get("description"), cols.get("payee")) else ""})

    # Card exports often list charges as positive. Guess, unless told.
    if flip is None:
        typed = cols.get("type") is not None or cols.get("debit") is not None
        pos = sum(1 for p in parsed if p["amount"] > 0)
        pays_neg = sum(1 for p in parsed if p["amount"] < 0 and re.search(r"payment|thank you|autopay|credit", p["description"], re.I))
        neg = len(parsed) - pos
        flip = (not typed) and parsed and pos > 0.7 * len(parsed) and (pays_neg >= max(1, 0.6 * neg))
    if flip:
        for p in parsed:
            p["amount"] = -p["amount"]
    return {"header": header, "columns": cols, "guessed": guessed, "date_format": fmt, "flip": bool(flip),
            "rows": parsed, "skipped": skipped, "preset": preset}


# ---------------------------------------------------------------- mapping

def _cats(db: Session) -> list[Category]:
    return list(db.scalars(select(Category).where(category_clause(Category, "personal")).order_by(Category.name)))


SYNONYMS: dict[str, str | tuple[str, ...]] = {"restaurants": "dining", "food & dining": "dining", "fast food": "dining", "coffee shops": "dining",
            "gas & fuel": "gas & auto", "gas": "gas & auto", "auto & transport": "gas & auto", "auto insurance": "insurance",
            "shopping": "shopping", "clothing": "shopping", "electronics & software": "shopping", "amazon": "shopping",
            "paycheck": ("paycheck", "paycheck – full-time"), "income": "other income", "salary": ("paycheck", "paycheck – full-time"),
            "student loan": "loan payments", "loan payment": "loan payments", "auto payment": "car payment",
            "mortgage & rent": "housing (to house)", "rent": "housing (to house)", "transfer": "transfers",
            "credit card payment": "transfers", "internal transfer": "transfers", "mobile phone": "phone",
            "television": "subscriptions", "streaming": "subscriptions", "entertainment": "entertainment",
            "health & fitness": "health", "gym": "health", "doctor": "health", "pharmacy": "health",
            "personal care": "personal care", "hair": "personal care", "gifts & donations": "gifts", "charity": "gifts",
            "travel": "travel", "air travel": "travel", "hotel": "travel", "groceries": "groceries", "supermarkets": "groceries",
            "fees & charges": "fees", "bank fee": "fees", "service fee": "fees", "investments": "investing",
            "education": "education", "tuition": "education", "utilities": "housing (to house)",
            # Rocket Money / Monarch / Copilot names
            "dining & drinks": "dining", "restaurants & bars": "dining", "internal transfers": "transfers", "savings transfer": "transfers", "ignore": "transfers", "entertainment & rec.": "entertainment", "entertainment & recreation": "entertainment", "gas & electric": "housing (to house)", "health & wellness": "health",
            "medical": "health", "travel & vacation": "travel", "loan repayment": "loan payments",
            "student loans": "loan payments", "car payment": "car payment", "charitable donations": "gifts",
            "investment": "investing", "paychecks": ("paycheck", "paycheck – full-time"),
            "interest": "other income", "fees": "fees", "financial fees": "fees"}
AUTO = {"uncategorized", "other", "misc", "miscellaneous", ""}


def map_category(name: str, cats: list[Category]) -> str:
    """Point a category name from the file at one of yours ('cat:id'), a new one ('new:Name') or nothing ('skip')."""
    if not name.strip():
        return "skip"
    n = _norm(name)
    if n in AUTO:
        return "auto"  # let Fiscally Fit sort these like a bank sync would
    by = {_norm(c.name): c for c in cats}
    if n in by:
        return f"cat:{by[n].id}"
    for key in (n, n.split(":")[-1].strip(), n.split(">")[-1].strip()):
        syn = SYNONYMS.get(key)
        for alias in (syn if isinstance(syn, tuple) else (syn,)):
            if alias and alias in by:
                return f"cat:{by[alias].id}"
    best, score = None, 0.0
    for cn, c in by.items():
        sc = SequenceMatcher(None, cn, n).ratio()
        if cn in n or n in cn:
            sc = max(sc, 0.86)
        if sc > score:
            best, score = c, sc
    if best is not None and score >= 0.82:
        return f"cat:{best.id}"
    return f"new:{name.strip()[:60].capitalize() if name.strip().isupper() else name.strip()[:60]}"


def _accounts(db: Session) -> list[Account]:
    return list(db.scalars(select(Account).where(account_clause(Account, "personal")).order_by(Account.name)))


def _guess_type(name: str) -> str:
    n = name.lower()
    if re.search(r"card|credit|visa|mastercard|amex|discover|sapphire|freedom", n):
        return "credit"
    if re.search(r"saving", n):
        return "savings"
    if re.search(r"loan", n):
        return "loan"
    return "checking"


def map_account(name: str, accts: list[Account], plain: str = "", last4: str = "", institution: str = "") -> str:
    if not name:
        return ""
    n, pn = _norm(name), _norm(plain or name)
    for a in accts:
        if _norm(a.label) in (n, pn) or _norm(a.name) in (n, pn):
            return f"acct:{a.id}"
    if last4:
        for a in accts:
            if last4 in (a.name or "") or last4 in (a.display_name or ""):
                return f"acct:{a.id}"
    best, score = None, 0.0
    for a in accts:
        cand = [_norm(a.label), _norm(a.name), _norm(f"{a.institution or ''} {a.name}")]
        sc = max(SequenceMatcher(None, c, pn).ratio() for c in cand)
        if sc > score:
            best, score = a, sc
    return f"acct:{best.id}" if best is not None and score >= 0.86 else f"new:{name.strip()[:80]}"


def _dupe_index(db: Session, acct_ids: list[int], start: date, end: date) -> dict[tuple, list]:
    """Transactions already in Fiscally Fit, by (account, amount)."""
    out: dict[tuple, list] = defaultdict(list)
    if not acct_ids:
        return out
    for t in db.scalars(select(Transaction).where(Transaction.account_id.in_(acct_ids), Transaction.posted >= start - timedelta(days=4),
                                                  Transaction.posted <= end + timedelta(days=4),
                                                  or_(Transaction.duplicate_of.is_(None), Transaction.moved_to.is_not(None)))):
        out[(t.account_id, Decimal(t.amount))].append([t.posted, (t.description or "").lower(), False, t.source in BANK_SOURCES])
    return out


def _key(r: dict) -> tuple:
    return (r["date"], Decimal(r["amount"]), re.sub(r"[^a-z0-9]", "", (r["description"] or "").lower())[:24])


def find_twins(rows: list[dict]) -> dict[str, str]:
    """File accounts that are really the same account listed twice (e.g. a card linked twice in Rocket Money):
    {copy: original} when nearly every transaction of the smaller one also appears in the other."""
    keys: dict[str, Counter] = defaultdict(Counter)
    for r in rows:
        if r["account"]:
            keys[r["account"]][_key(r)] += 1
    names = sorted(keys, key=lambda n: -sum(keys[n].values()))
    twins: dict[str, str] = {}
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if b in twins or a in twins:
                continue
            small = sum(keys[b].values())
            if small < 3:
                continue
            overlap = sum((keys[a] & keys[b]).values())
            if overlap >= 0.8 * small:
                twins[b] = a
    return twins


def plan_rows(db: Session, rows: list[dict], target: str, acct_map: dict[str, str], include_ignored: bool = False) -> list[dict]:
    """Decide, row by row, what happens: new / already in Fiscally Fit / copy from a twin account / hidden in the source app."""
    twins = find_twins(rows)
    dest = {name: (acct_map.get(name) or (acct_map.get(twins[name]) if name in twins else None) or target)
            for name in {r["account"] for r in rows}}
    existing_ids = {int(v[5:]) for v in dest.values() if v and v.startswith("acct:")}
    idx = _dupe_index(db, list(existing_ids), min(r["date"] for r in rows), max(r["date"] for r in rows)) if rows else {}
    seen: dict[tuple, list] = defaultdict(list)  # (dest, key) -> [source accounts of rows already planned]
    out = []
    for r in rows:
        d = dest.get(r["account"]) or target
        if r.get("ignored") and not include_ignored:
            out.append({"row": r, "dest": d, "status": "ignored", "why": "Hidden (ignored) in the app you exported from"})
            continue
        if d.startswith("acct:"):
            hit = _match_existing(r, int(d[5:]), idx)
            if hit:
                out.append({"row": r, "dest": d, "status": hit[0], "why": hit[1]})
                continue
        k = (d, _key(r))
        srcs = seen[k]
        other = next((i for i, s_ in enumerate(srcs) if s_ != r["account"]), None)
        if other is not None:
            srcs.pop(other)
            out.append({"row": r, "dest": d, "status": "twin",
                        "why": f"Same as a row from {twins.get(r['account']) or 'another listing of this account'}"})
            continue
        srcs.append(r["account"])
        out.append({"row": r, "dest": d, "status": "new", "why": ""})
    return out


def _match_existing(row: dict, acct_id: int, idx: dict) -> tuple[str, str] | None:
    """(status, why) when this row is already in Fiscally Fit. A bank (SimpleFIN) row with the same amount within 3 days
    always counts, even worded differently; anything else needs a day apart or a similar description."""
    cands = [e for e in idx.get((acct_id, Decimal(row["amount"])), []) if not e[2]]
    cands.sort(key=lambda e: (not e[3], abs((e[0] - row["date"]).days)))
    for e in cands:
        gap = abs((e[0] - row["date"]).days)
        if e[3] and gap <= 3:
            e[2] = True
            return "bank", f"Already synced from your bank: {e[0]:%b %d, %Y} · {e[1][:40]}"
        if gap <= 1 or (gap <= 3 and SequenceMatcher(None, e[1], row["description"].lower()).ratio() > 0.5):
            e[2] = True
            return "existing", f"Already in Fiscally Fit: {e[0]:%b %d, %Y} · {e[1][:40]}"
    return None


def _account_options(rows: list[dict], accts: list[Account]) -> list[dict]:
    info: dict[str, dict] = {}
    for r in rows:
        if r["account"] and r["account"] not in info:
            info[r["account"]] = {"name": r["account"], "institution": r.get("institution") or "", "type": r.get("account_type") or "",
                                  "count": 0, "first": r["date"], "last": r["date"],
                                  "map": map_account(r["account"], accts, r.get("account_name") or "", r.get("last4") or "", r.get("institution") or "")}
        if r["account"]:
            i = info[r["account"]]
            i["count"] += 1
            i["first"], i["last"] = min(i["first"], r["date"]), max(i["last"], r["date"])
    return list(info.values())


def preview(db: Session, text: str, filename: str = "", cols: dict | None = None, flip: bool | None = None,
            target: str | None = None, acct_map: dict | None = None, include_ignored: bool = False) -> dict:
    p = read(text, cols, flip)
    rows = p["rows"]
    cats, accts = _cats(db), _accounts(db)
    file_cats = Counter(r["category"] for r in rows if r["category"])
    opts = _account_options(rows, accts)
    twins = find_twins(rows)
    amap = {o["name"]: o["map"] for o in opts}
    for copy, orig in twins.items():
        amap[copy] = amap.get(orig, amap.get(copy))
    amap.update(acct_map or {})
    default_target = target or f"new:{re.sub(r'[._-]+', ' ', re.sub(r'(?i)[.]csv$', '', filename)).strip()[:60] or 'Imported account'}"
    planned = plan_rows(db, rows, default_target, amap, include_ignored) if rows else []
    status = Counter(x["status"] for x in planned)
    excluded = [x for x in planned if x["status"] != "new"]
    keep = [x["row"] for x in planned if x["status"] == "new"]
    for o in opts:
        o["map"] = amap.get(o["name"], o["map"])
        o["twin_of"] = twins.get(o["name"])
        o["new_rows"] = sum(1 for x in planned if x["row"]["account"] == o["name"] and x["status"] == "new")
        o["first"], o["last"] = o["first"].isoformat(), o["last"].isoformat()
    return {
        "preset": p["preset"], "header": p["header"], "columns": p["columns"], "date_format": p["date_format"], "flip": p["flip"],
        "count": len(rows), "skipped": p["skipped"], "to_import": len(keep),
        "excluded": {"bank": status.get("bank", 0), "existing": status.get("existing", 0), "twin": status.get("twin", 0),
                     "ignored": status.get("ignored", 0)},
        "excluded_rows": [{"date": x["row"]["date"].isoformat(), "amount": float(x["row"]["amount"]), "description": x["row"]["description"],
                           "account": x["row"]["account"], "status": x["status"], "why": x["why"]} for x in excluded[:300]],
        "first": min(r["date"] for r in rows).isoformat() if rows else None,
        "last": max(r["date"] for r in rows).isoformat() if rows else None,
        "money_in": float(sum(r["amount"] for r in keep if r["amount"] > 0)),
        "money_out": float(sum(r["amount"] for r in keep if r["amount"] < 0)),
        "sample": [{k: (v.isoformat() if isinstance(v, date) else float(v) if isinstance(v, Decimal) else v)
                    for k, v in r.items()} for r in keep[:8]],
        "file_categories": [{"name": n, "count": k, "map": map_category(n, cats)} for n, k in file_cats.most_common()],
        "file_accounts": opts,
        "target": default_target,
        "categories": [{"id": c.id, "name": c.name, "kind": c.kind} for c in cats],
        "accounts": [{"id": a.id, "name": a.label, "type": a.type} for a in accts],
    }


def run_import(db: Session, text: str, cols: dict | None, flip: bool | None, target: str | None,
               cat_map: dict[str, str], acct_map: dict[str, str], use_ai: bool = True, include_ignored: bool = False) -> dict:
    from .autocat import auto_categorize
    from .seed import default_group

    p = read(text, cols, flip)
    rows = p["rows"]
    if not rows:
        raise ValueError("No transactions found in that file")
    cats = {c.id: c for c in _cats(db)}
    by_name = {c.name.lower(): c for c in cats.values()}
    accts = {a.id: a for a in _accounts(db)}
    target = target or "new:Imported account"
    info = {o["name"]: o for o in _account_options(rows, list(accts.values()))}
    twins = find_twins(rows)
    amap = {n: (acct_map.get(n) or (acct_map.get(twins[n]) if n in twins else None) or o["map"] or target) for n, o in info.items()}

    made: dict[str, Account] = {}

    def account_for(ref: str, file_name: str = "") -> Account:
        if ref.startswith("acct:") and int(ref[5:]) in accts:
            return accts[int(ref[5:])]
        name = (ref[4:] if ref.startswith("new:") else ref).strip()[:120] or "Imported account"
        if name.lower() in made:
            return made[name.lower()]
        for a in accts.values():
            if a.name.lower() == name.lower() and a.is_manual:
                made[name.lower()] = a
                return a
        o = info.get(file_name) or {}
        kind = o.get("type", "")
        typ = "credit" if "credit" in kind else "loan" if "loan" in name.lower() else ("savings" if "saving" in name.lower() else
              "checking" if kind == "cash" else _guess_type(name))
        a = Account(name=name, book="personal", owner_id=owner(), type=typ, is_manual=True, balance=Decimal("0"),
                    institution=o.get("institution") or "Imported from CSV")
        db.add(a)
        db.flush()
        accts[a.id] = a
        made[name.lower()] = a
        return a

    planned = plan_rows(db, rows, target, amap, include_ignored)
    # turn destination refs into real accounts (creating new ones once)
    ref_acct: dict[str, Account] = {}
    for x in planned:
        if x["status"] == "new" and x["dest"] not in ref_acct:
            src = next((n for n, m in amap.items() if m == x["dest"]), x["row"]["account"])
            ref_acct[x["dest"]] = account_for(x["dest"], src)

    def category_for(name: str) -> int | None:
        ref = cat_map.get(name) or map_category(name, list(cats.values()))
        if ref.startswith("cat:") and int(ref[4:]) in cats:
            return int(ref[4:])
        if ref.startswith("new:") and ref[4:].strip():
            nm = ref[4:].strip()[:80]
            c = by_name.get(nm.lower())
            if c is None:
                kind = "income" if re.search(r"income|paycheck|salary|interest|refund", nm, re.I) else "expense"
                c = Category(book="personal", owner_id=owner(), name=nm, kind=kind, color="#8C7FFF", group_name=default_group(nm, kind))
                db.add(c)
                db.flush()
                cats[c.id], by_name[nm.lower()] = c, c
            return c.id
        return None  # "auto" / "skip": sorted below like a bank sync

    cat_ids = {name: category_for(name) for name in {r["category"] for r in rows if r["category"]}}
    added, from_file = [], 0
    for x in planned:
        if x["status"] != "new":
            continue
        r = x["row"]
        cid = cat_ids.get(r["category"]) if r["category"] else None
        t = Transaction(account_id=ref_acct[x["dest"]].id, posted=r["date"], amount=r["amount"], description=r["description"],
                        payee=r["payee"] or clean_payee(r["description"]), notes=r["notes"] or None, source="csv",
                        category_id=cid, cat_source="import" if cid else None, reviewed=True)
        db.add(t)
        added.append(t)
        from_file += 1 if cid else 0
    db.flush()
    todo = [t for t in added if t.category_id is None]
    for t in todo:
        db.refresh(t)
    counts = auto_categorize(db, todo, use_ai=use_ai and len(todo) <= 400) if todo else {"rule": 0, "history": 0, "ai": 0}
    db.commit()
    try:  # card payments / transfers aren't spending
        from .transfers import detect
        counts["transfers"] = detect(db, since=min((t.posted for t in added), default=None), ids=[t.id for t in added])["filed"]
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Finding transfers failed")
    status = Counter(x["status"] for x in planned)
    return {"added": len(added), "bank": status.get("bank", 0), "existing": status.get("existing", 0), "twin": status.get("twin", 0), "ignored": status.get("ignored", 0),
            "skipped": p["skipped"], "from_file": from_file, "rule": counts.get("rule", 0), "history": counts.get("history", 0),
            "ai": counts.get("ai", 0), "uncategorized": sum(1 for t in added if t.category_id is None),
            "accounts": sorted({a.label for a in ref_acct.values()}), "transfers": counts.get("transfers", 0)}


# ---------------------------------------------------------------- double-check before importing

def check(db: Session, text: str, filename: str = "", cols: dict | None = None, flip: bool | None = None,
          target: str | None = None, acct_map: dict | None = None, include_ignored: bool = False) -> dict:
    """Compare the file with what's already in Fiscally Fit, before anything is imported.

    Row by row: whether each row would be added, or is already here (from the bank or an earlier import), and what it
    matched. Month by month, per account: what the file has, what Fiscally Fit already has, and what the month would
    hold after the import, with a flag where the totals suggest something would be counted twice or is missing."""
    p = read(text, cols, flip)
    rows = p["rows"]
    if not rows:
        return {"rows": [], "months": [], "summary": {}}
    opts = _account_options(rows, _accounts(db))
    twins = find_twins(rows)
    amap = {o["name"]: o["map"] for o in opts}
    for copy, orig in twins.items():
        amap[copy] = amap.get(orig, amap.get(copy))
    amap.update(acct_map or {})
    default_target = target or "new:Imported account"
    planned = plan_rows(db, rows, default_target, amap, include_ignored)
    names = {a.id: a.name for a in _accounts(db)}

    def dest_name(d: str) -> str:
        return names.get(int(d[5:]), d) if d.startswith("acct:") else f"{d[4:]} (new account)"

    out_rows = [{"status": x["status"], "date": x["row"]["date"].isoformat(), "file_account": x["row"]["account"],
                 "into": dest_name(x["dest"]), "payee": x["row"]["payee"], "amount": float(x["row"]["amount"]),
                 "category": x["row"]["category"], "matched": x["why"]} for x in planned]

    # month by month per destination account
    m: dict[tuple, dict] = {}
    for x in planned:
        key = (x["dest"], x["row"]["date"].strftime("%Y-%m"))
        e = m.setdefault(key, {"file_rows": 0, "file_total": 0.0, "add_rows": 0, "add_total": 0.0, "matched_rows": 0})
        a = float(x["row"]["amount"])
        e["file_rows"] += 1
        e["file_total"] += a
        if x["status"] == "new":
            e["add_rows"] += 1
            e["add_total"] += a
        elif x["status"] in ("bank", "existing"):
            e["matched_rows"] += 1
    acct_ids = {int(d[5:]) for d, _ in m if d.startswith("acct:")}
    have: dict[tuple, list] = defaultdict(lambda: [0, 0.0])
    if acct_ids:
        first, last = min(r["date"] for r in rows), max(r["date"] for r in rows)
        for t in db.scalars(select(Transaction).where(Transaction.account_id.in_(acct_ids), Transaction.posted >= first.replace(day=1),
                                                      Transaction.posted <= last, Transaction.duplicate_of.is_(None),
                                                      Transaction.parent_id.is_(None))):
            h = have[(f"acct:{t.account_id}", t.posted.strftime("%Y-%m"))]
            h[0] += 1
            h[1] += float(t.amount)
    months = []
    for (d, month), e in sorted(m.items(), key=lambda kv: (dest_name(kv[0][0]), kv[0][1])):
        n_have, t_have = have.get((d, month), (0, 0.0))
        after = t_have + e["add_total"]
        flag = ""
        if n_have and e["add_rows"] and abs(t_have - e["file_total"]) < 0.01:
            flag = "Already matches the file's total here: adding these rows would count them twice"
        elif n_have and e["add_rows"] and e["matched_rows"] == 0:
            flag = "This account already has this month, but nothing in the file matched it: check the account choice"
        months.append({"into": dest_name(d), "month": month, "file_rows": e["file_rows"], "file_total": round(e["file_total"], 2),
                       "already_rows": n_have, "already_total": round(t_have, 2), "matched_rows": e["matched_rows"],
                       "add_rows": e["add_rows"], "add_total": round(e["add_total"], 2), "after_total": round(after, 2),
                       "flag": flag})
    status = Counter(x["status"] for x in planned)
    return {"rows": out_rows, "months": months,
            "summary": {"rows": len(planned), "new": status.get("new", 0), "bank": status.get("bank", 0),
                        "existing": status.get("existing", 0), "twin": status.get("twin", 0),
                        "ignored": status.get("ignored", 0), "flagged_months": sum(1 for x in months if x["flag"])}}


def check_csv(report: dict, kind: str) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    if kind == "months":
        w.writerow(["Account", "Month", "Rows in file", "File total", "Already in Fiscally Fit (rows)", "Already total",
                    "Rows matched", "Rows to add", "Amount to add", "Month total after import", "Check"])
        for x in report["months"]:
            w.writerow([x["into"], x["month"], x["file_rows"], f"{x['file_total']:.2f}", x["already_rows"], f"{x['already_total']:.2f}",
                        x["matched_rows"], x["add_rows"], f"{x['add_total']:.2f}", f"{x['after_total']:.2f}", x["flag"]])
    else:
        label = {"new": "Will be added", "bank": "Skipped: already from your bank", "existing": "Skipped: already imported",
                 "twin": "Skipped: same row listed twice in the file", "ignored": "Skipped: ignored in the source app"}
        w.writerow(["Result", "Date", "Account in file", "Goes into", "Payee", "Amount", "Category", "Matched"])
        for x in report["rows"]:
            w.writerow([label.get(x["status"], x["status"]), x["date"], x["file_account"], x["into"], x["payee"],
                        f"{x['amount']:.2f}", x["category"], x["matched"]])
    return buf.getvalue()
