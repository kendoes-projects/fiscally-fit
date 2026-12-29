"""Full review: the bigger model reads a summary of everything already sorted (CSV imports and bank data),
finds trends, data problems and miscategorized payees, and suggests fixes you can apply one by one (with undo).

Runs only when you press the button. To keep it cheap, the model gets a compact digest (monthly totals,
top places, payees filed under more than one category, odd rows), not every transaction."""
import json
import re
import statistics
from collections import Counter, defaultdict
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import ai, settings_store
from .access import category_clause, owner
from .models import Account, Category, Transaction
from .stats import add_months, book_transactions, classify, month_for

MAX_PAYEES = 120
MAX_MIXED = 80


def _money(x) -> str:
    return f"${float(x):,.0f}"


def digest(db: Session, start: date | None, end: date, book: str = "personal") -> dict:
    """Everything the model needs, already added up."""
    first = start or date(2000, 1, 1)
    txs = sorted((t for t in book_transactions(db, book, first, end) if not t.pending), key=lambda t: (t.posted, t.id))
    if not txs:
        return {"count": 0}
    start = min(t.posted for t in txs)
    cats = {c.id: c for c in db.scalars(select(Category).where(category_clause(Category, book)))}

    months: dict[str, dict] = defaultdict(lambda: {"in": Decimal(0), "out": Decimal(0), "by_cat": defaultdict(Decimal)})
    by_payee: dict[str, list[Transaction]] = defaultdict(list)
    sources = Counter()
    src_months: dict[str, set] = defaultdict(set)
    uncategorized = 0
    for t in txs:
        m = month_for(t, book).strftime("%Y-%m")
        kind = classify(t, book)
        sources[t.source or "manual"] += 1
        src_months[t.source or "manual"].add(m)
        if t.category_id is None:
            uncategorized += 1
        if kind == "expense":
            months[m]["out"] += -t.amount
            months[m]["by_cat"][t.category.name if t.category else "Uncategorized"] += -t.amount
        elif kind in ("income", "contribution"):
            months[m]["in"] += t.amount
        by_payee[ai._norm_payee(t)].append(t)

    month_lines = []
    for m in sorted(months):
        d = months[m]
        top = sorted(d["by_cat"].items(), key=lambda kv: -kv[1])[:8]
        month_lines.append(f"{m}: in {_money(d['in'])}, spent {_money(d['out'])} | " + ", ".join(f"{n} {_money(v)}" for n, v in top))

    cat_tot = defaultdict(Decimal)
    for d in months.values():
        for n, v in d["by_cat"].items():
            cat_tot[n] += v
    nmonths = max(1, len(months))

    payee_lines, mixed, mixed_lines = [], [], []
    ranked = sorted(by_payee.items(), key=lambda kv: -sum(abs(t.amount) for t in kv[1]))
    for key, ts in ranked[:MAX_PAYEES]:
        cc = Counter(t.category.name if t.category else "Uncategorized" for t in ts)
        amts = [float(-t.amount) for t in ts if t.amount < 0]
        payee_lines.append(f"{key} | {len(ts)}x | total {_money(sum(-t.amount for t in ts))} | typical {_money(statistics.median(amts)) if amts else '-'}"
                           f" | {', '.join(f'{n} {k}' for n, k in cc.most_common(3))} | {ts[0].posted:%Y-%m}..{ts[-1].posted:%Y-%m}")
    for key, ts in ranked:
        cc = Counter(t.category_id for t in ts if t.category_id)
        if len(cc) < 2 or len(ts) < 3:
            continue
        mixed.append(key)
        names = ", ".join(f"{cats[c].name if c in cats else '?'} x{k}" for c, k in cc.most_common(4))
        sample = "; ".join(f"{t.posted:%Y-%m-%d} {float(t.amount):+.2f} \"{(t.description or '')[:40]}\" [{t.category.name if t.category else '-'}]"
                           for t in ts[-3:])
        mixed_lines.append(f"{key} | {len(ts)}x | filed as: {names} | recent: {sample}")
        if len(mixed_lines) >= MAX_MIXED:
            break

    money_lines = _money_moves(db, txs, by_payee) if book == "personal" else []

    big = sorted((t for t in txs if t.amount < 0), key=lambda t: t.amount)[:15]
    big_lines = [f"{t.posted:%Y-%m-%d} {"-" if t.amount < 0 else "+"}${abs(float(t.amount)):,.2f} {(t.payee or t.description)[:40]} [{t.category.name if t.category else 'Uncategorized'}] ({t.source})"
                 for t in big]
    gaps = [m for m in _month_range(start, end) if m not in months]
    return {
        "count": len(txs), "start": start.isoformat(), "end": end.isoformat(), "months": len(months), "uncategorized": uncategorized,
        "sources": dict(sources), "source_months": {k: f"{min(v)}..{max(v)}" for k, v in src_months.items()},
        "gaps": gaps, "mixed_payees": len(mixed), "categories": sorted(c.name for c in cats.values() if c.kind in ("expense", "income", "contribution")),
        "text": "\n".join([
            f"PERIOD {start} to {end}, {len(txs)} transactions, {uncategorized} uncategorized.",
            "SOURCES (where rows came from; csv = file import, simplefin = bank sync, manual/ledger = typed): "
            + ", ".join(f"{k} {v} rows ({f'{min(src_months[k])}..{max(src_months[k])}'})" for k, v in sources.items()),
            f"MONTHS WITH NO DATA AT ALL: {', '.join(gaps) or 'none'}",
            "\nMONTHLY TOTALS (income, spending, top categories):", *month_lines,
            "\nCATEGORY AVERAGES PER MONTH: " + ", ".join(f"{n} {_money(v / nmonths)}" for n, v in sorted(cat_tot.items(), key=lambda kv: -kv[1])[:25]),
            "\nTOP PLACES (payee | times | total | typical | categories used | first..last):", *payee_lines,
            "\nPAYEES FILED UNDER MORE THAN ONE CATEGORY:", *(mixed_lines or ["(none)"]),
            "\nBIGGEST SINGLE CHARGES:", *big_lines,
            *(["\nCARD PAYMENTS & TRANSFERS CHECK:", *money_lines] if money_lines else []),
        ]),
    }


NOT_IN_LEDGER = "Card payments (card not tracked)"
OLD_NOT_IN_LEDGER = "Card payments (card not in Ledger)"  # name used by installs from before the rename
MONEY_WORDS = re.compile(r"(payment|pmt|pymt|epay|autopay|transfer|xfer|crd|card|credit|amex|american express|discover|"
                         r"chase|citi|capital one|apple ?card|gs bank|synchrony|barclay|bilt|savings|brokerage|robinhood|"
                         r"fidelity|vanguard|schwab|edward jones|venmo|zelle|paypal|cash app)", re.I)


def _money_moves(db: Session, txs: list, by_payee: dict) -> list[str]:
    """Payees that look like card payments or transfers, how they're filed now, whether the card/account they go to
    is in Fiscally Fit, and whether a matching deposit shows up in another of your accounts. Lets the model check that
    card payments aren't counted as spending - and that payments to cards Fiscally Fit can't see aren't hidden as Transfers."""
    from .transfers import _card_in_ledger
    accts = list(db.scalars(select(Account).where(Account.book == "personal", Account.owner_id == owner(), Account.hidden.is_(False))))
    ins = defaultdict(list)
    for t in txs:
        if t.amount > 0:
            ins[t.amount].append(t)
    lines = ["Your accounts in Fiscally Fit: " + "; ".join(f"{a.label} ({a.type})" for a in accts)]
    rows = []
    for key, ts in by_payee.items():
        outs = [t for t in ts if t.amount < 0]
        if not outs or not any(MONEY_WORDS.search(f"{t.payee} {t.description}") for t in outs):
            continue
        cats = Counter(t.category.name if t.category else "Uncategorized" for t in outs)
        kinds = Counter(classify(t, "personal") for t in outs)
        matched = sum(1 for t in outs if any(i.account_id != t.account_id and abs((i.posted - t.posted).days) <= 4
                                             for i in ins.get(-t.amount, [])))
        card = _card_in_ledger(db, outs[-1], f"{outs[-1].payee} {outs[-1].description}")
        total = sum(-t.amount for t in outs)
        rows.append((total, f"{key} | {len(outs)}x out | {_money(total)} | filed as {', '.join(f'{n} {k}' for n, k in cats.most_common(3))}"
                            f" | counted as {', '.join(f'{k} {v}' for k, v in kinds.most_common(2))}"
                            f" | matching deposit in another of your accounts {matched}/{len(outs)}"
                            f" | card brand in Fiscally Fit: {'yes' if card else 'no'}"
                            f" | e.g. \"{(outs[-1].description or outs[-1].payee)[:50]}\""))
    rows.sort(key=lambda r: -r[0])
    return lines + ([r[1] for r in rows[:40]] or ["(nothing that looks like a card payment or transfer)"])


def _month_range(a: date, b: date) -> list[str]:
    out, m = [], a.replace(day=1)
    while m <= b:
        out.append(m.strftime("%Y-%m"))
        m = add_months(m, 1)
    return out


SYSTEM = ("You are a careful personal-finance reviewer doing a final check of someone's categorized transaction history "
          "(a mix of CSV imports and live bank data). Use ONLY the figures given. Be specific: name months, "
          "places and dollar amounts. Plain, friendly language, no jargon. Don't lecture. "
          "fixes: only payees whose category is clearly wrong or inconsistent (e.g. the same grocery store split across "
          "Groceries and Shopping, a credit-card payment counted as spending, a paycheck filed as Other income). "
          "Pick the target from the existing category list; use 'from' = the wrong category to change (or 'any' to put every "
          "row for that payee in the target). Never suggest moving transfers or card payments into a spending category, "
          "with ONE exception below. "
          "CARD PAYMENTS & TRANSFERS CHECK (when present): Fiscally Fit counts card spending when the purchase posts on the card, "
          "so a payment to a card that IS in Fiscally Fit must be filed as Transfers (otherwise it's counted twice), and so must "
          "a move between two of the person's own accounts (a matching deposit in another account is strong evidence). "
          "But a payment to a card that is NOT in Fiscally Fit is the only record of that spending, so it must NOT be in "
          "Transfers: suggest moving it to 'Card payments (card not tracked)'. Money sent to other people (Zelle, Venmo, "
          "Cash App, PayPal) is spending, not a transfer, unless a matching deposit shows it went to their own account. "
          "For these fixes set kind = 'money'; for ordinary category fixes kind = 'category'. Mention any amounts that "
          "were being double-counted in data_issues.")

SCHEMA = {"type": "object", "properties": {
    "summary": {"type": "string", "description": "3-5 sentences: the big picture"},
    "trends": {"type": "array", "items": {"type": "object", "properties": {
        "title": {"type": "string"}, "detail": {"type": "string"}, "kind": {"type": "string", "enum": ["up", "down", "steady", "note"]}},
        "required": ["title", "detail", "kind"]}},
    "data_issues": {"type": "array", "items": {"type": "object", "properties": {
        "title": {"type": "string"}, "detail": {"type": "string"}}, "required": ["title", "detail"]}},
    "fixes": {"type": "array", "items": {"type": "object", "properties": {
        "payee": {"type": "string", "description": "payee key exactly as written in the data"},
        "kind": {"type": "string", "enum": ["category", "money"]},
        "from": {"type": "string"}, "to": {"type": "string"}, "reason": {"type": "string"}},
        "required": ["payee", "from", "to", "reason"]}},
    "opportunities": {"type": "array", "items": {"type": "object", "properties": {
        "title": {"type": "string"}, "detail": {"type": "string"}, "monthly": {"type": "number"}},
        "required": ["title", "detail", "monthly"]}},
}, "required": ["summary", "trends", "data_issues", "fixes", "opportunities"]}


HOUSE_NOTE = ("This is a shared household ledger for two housemates. Money coming in is each person's contribution "
              "(not income); spending is shared bills and supplies (rent, utilities, internet, food, cat, house supplies). "
              "Talk about it as the household's money. ")


def _key(book: str) -> str:
    return "full_review_last" if book == "personal" else "full_review_house"


def run(db: Session, months: int | None = None, book: str = "personal") -> dict:
    cfg = ai.cloud_settings(db)
    if not cfg["ready"]:
        raise ai.AIError("The bigger model isn't set up. Add a provider, API key and model in Settings → AI.")
    end = date.today()
    start = add_months(end.replace(day=1), -(months - 1)) if months else None
    auto = 0
    if book == "personal":
        try:
            from .transfers import detect
            auto = detect(db, owner_id=owner())["filed"]
        except Exception:  # noqa: BLE001
            db.rollback()
    d = digest(db, start, end, book)
    if not d["count"]:
        raise ai.AIError(f"There are no {book.title()} transactions to review yet.")
    system = (HOUSE_NOTE + SYSTEM) if book == "house" else SYSTEM
    raw = ai.cloud_chat(db, system, "CATEGORIES YOU CAN USE: " + ", ".join(d["categories"]) + "\n\n" + d["text"], SCHEMA, timeout=300)
    try:
        out = json.loads(raw)
    except ValueError as exc:
        raise ai.AIError("The model's answer couldn't be read. Try again.") from exc
    out["fixes"] = [f for f in (_check_fix(db, f, book) for f in out.get("fixes") or []) if f]
    report = {**{k: out.get(k) or ([] if k != "summary" else "") for k in ("summary", "trends", "data_issues", "fixes", "opportunities")},
              "model": cfg["model"], "made": datetime.now().isoformat(timespec="minutes"), "months": months, "book": book,
              "auto_transfers": auto,
              "stats": {k: d[k] for k in ("count", "start", "end", "months", "uncategorized", "sources", "source_months", "gaps", "mixed_payees")}}
    settings_store.put(db, _key(book), json.dumps(report))
    db.commit()
    return report


def _matching(db: Session, payee: str, cat_from: str, book: str = "personal") -> tuple[list[Transaction], Category | None]:
    cats = {c.name.lower(): c for c in db.scalars(select(Category).where(category_clause(Category, book)))}
    src = None if cat_from.lower() in ("any", "uncategorized", "") else cats.get(cat_from.lower())
    rows = [t for t in book_transactions(db, book, date(2000, 1, 1), date.today()) if ai._norm_payee(t) == payee]
    rows.sort(key=lambda t: (t.posted, t.id))
    if cat_from.lower() == "uncategorized":
        rows = [t for t in rows if t.category_id is None]
    elif src is not None:
        rows = [t for t in rows if t.category_id == src.id]
    elif cat_from.lower() != "any":
        rows = []
    return rows, src


def _check_fix(db: Session, f: dict, book: str = "personal") -> dict | None:
    cats = {c.name.lower(): c for c in db.scalars(select(Category).where(category_clause(Category, book)))}
    to = cats.get(str(f.get("to", "")).lower())
    if str(f.get("to", "")).lower().startswith("card payments (card not"):
        to = cats.get(NOT_IN_LEDGER.lower()) or cats.get(OLD_NOT_IN_LEDGER.lower())
    if to is None and book == "personal" and str(f.get("to", "")).lower().startswith("card payments (card not"):
        to = Category(book="personal", owner_id=owner(), name=NOT_IN_LEDGER, kind="expense", color="#A2845E", group_name="Debt")
        db.add(to)
        db.flush()
    payee = str(f.get("payee", "")).strip().lower()
    if not to or not payee:
        return None
    rows, _ = _matching(db, payee, str(f.get("from", "any")), book)
    rows = [t for t in rows if t.category_id != to.id]
    if not rows:
        return None
    kind = "money" if (f.get("kind") == "money" or to.kind == "transfer" or to.name in (NOT_IN_LEDGER, OLD_NOT_IN_LEDGER)) else "category"
    return {"payee": payee, "kind": kind, "from": f.get("from", "any"), "to": to.name, "to_id": to.id, "reason": str(f.get("reason", ""))[:240],
            "count": len(rows), "amount": float(sum(-t.amount for t in rows)), "applied": False,
            "example": (rows[-1].payee or rows[-1].description or "")[:60]}


def last(db: Session, book: str = "personal") -> dict | None:
    raw = settings_store.get(db, _key(book))
    return json.loads(raw) if raw else None


def fix_rows(db: Session, index: int, book: str = "personal") -> list[dict]:
    """The transactions a suggested fix covers (newest first)."""
    report = last(db, book)
    if not report or not (0 <= index < len(report["fixes"])):
        raise ai.AIError("That suggestion isn't there anymore. Run the review again.")
    f = report["fixes"][index]
    rows, _ = _matching(db, f["payee"], f["from"], book)
    changed = {u[0] for u in f.get("undo") or []}
    if f.get("applied"):  # after applying, show what was changed
        rows = [db.get(Transaction, i) for i in changed]
        rows = [t for t in rows if t is not None]
    return [{"id": t.id, "date": t.posted.isoformat(), "description": t.description, "payee": t.payee, "amount": float(t.amount),
             "account": t.account.label, "category": t.category.name if t.category else None, "source": t.source,
             "already": t.category_id == f["to_id"] and t.id not in changed}
            for t in sorted(rows, key=lambda t: (t.posted, t.id), reverse=True)]


def apply_fix(db: Session, index: int, only: list[int] | None = None, book: str = "personal") -> dict:
    report = last(db, book)
    if not report or not (0 <= index < len(report["fixes"])):
        raise ai.AIError("That suggestion isn't there anymore. Run the review again.")
    f = report["fixes"][index]
    rows, _ = _matching(db, f["payee"], f["from"], book)
    if only is not None:
        keep = set(only)
        rows = [t for t in rows if t.id in keep]
    undo = []
    for t in rows:
        if t.category_id == f["to_id"]:
            continue
        undo.append([t.id, t.category_id, t.category_manual, t.cat_source])
        t.category_id, t.category_manual, t.cat_source, t.reviewed = f["to_id"], True, "manual", True
    f["applied"], f["undo"], f["changed"] = True, undo, len(undo)
    settings_store.put(db, _key(book), json.dumps(report))
    db.commit()
    return report


def undo_fix(db: Session, index: int, book: str = "personal") -> dict:
    report = last(db, book)
    if not report or not (0 <= index < len(report["fixes"])) or not report["fixes"][index].get("applied"):
        raise ai.AIError("Nothing to undo there.")
    f = report["fixes"][index]
    for tid, cid, manual, src in f.get("undo") or []:
        t = db.get(Transaction, tid)
        if t is not None and t.category_id == f["to_id"]:
            t.category_id, t.category_manual, t.cat_source = cid, manual, src
    f["applied"], f["undo"] = False, []
    settings_store.put(db, _key(book), json.dumps(report))
    db.commit()
    return report


def make_rule(db: Session, index: int, book: str = "personal") -> dict:
    """'Always put this payee in that category' from a fix."""
    from .quick_rules import make
    report = last(db, book)
    if not report or not (0 <= index < len(report["fixes"])):
        raise ai.AIError("That suggestion isn't there anymore. Run the review again.")
    f = report["fixes"][index]
    ids = [u[0] for u in f.get("undo") or []] or [t.id for t in _matching(db, f["payee"], f["from"], book)[0]]
    r = make(db, {"book": book, "tx_ids": ids, "category_id": f["to_id"]})
    f["rule"] = r["pattern"]
    settings_store.put(db, _key(book), json.dumps(report))
    db.commit()
    return report
