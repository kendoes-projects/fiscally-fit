"""Principal vs interest: month by month, how much of each debt you paid down and how much interest it grew by.

For each card and loan, each month:
  start / end balance  - from the daily balance snapshots (or the loan tab's own figures for tracked loans)
  payments             - money paid in (card payments, loan payments)
  interest             - interest charged
  fees                 - late / annual / other fees
  new charges          - new purchases on a card (borrowing)
  principal paid       - payments - interest - fees (what actually reduced the debt)

Where the numbers come from, best first:
  * tracked loans (Student / Auto loan tabs): the loan engine replays every payment, interest first
  * cards: the card's own "INTEREST CHARGE" / fee lines; purchases are the other charges on the card
  * other loans with only balances: interest = end - start + payments (balances only go down by principal);
    when a month has no balance on both ends, it's estimated from the APR and marked as an estimate
Then a payoff outlook at today's payment: months to go and interest still to pay."""
import re
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import loans as L
from .access import account_clause
from .models import Account, BalanceSnapshot, Transaction
from .stats import add_months

INTEREST = re.compile(r"(interest charge|interest charged|purchase interest|cash advance interest|finance charge|"
                      r"\binterest\b(?! (earned|paid to you|payment))|int chg)", re.I)
FEE = re.compile(r"(late fee|annual fee|membership fee|foreign transaction fee|returned payment fee|cash advance fee|"
                 r"over ?limit fee|balance transfer fee|\bfee\b)", re.I)


def _r(x) -> float:
    return round(float(x) + 0.0, 2)


def _bal_at(db: Session, acct: Account, day: date) -> float | None:
    snap = db.scalar(select(BalanceSnapshot).where(BalanceSnapshot.account_id == acct.id, BalanceSnapshot.date <= day)
                     .order_by(BalanceSnapshot.date.desc()).limit(1))
    if snap is None or (day - snap.date).days > 10:
        return None
    return abs(float(snap.balance))


def _tracked(db: Session, months: list[date], today: date) -> dict[int, list[dict]]:
    """Tracked loans (Student / Auto tabs): replay to each month end; interest = what the balance grew by."""
    out: dict[int, list[dict]] = {}
    for kind in L.KINDS:
        tok = L.KIND.set(kind)
        try:
            accts = L.loan_accounts(db)
            ids = [a.id for a in accts]
            if not ids:
                continue
            loans, pays = L._loans(db, ids), L._payments(db, ids)
            plan = L.get_plan(db)
            by_acct = defaultdict(list)
            for ln in loans:
                by_acct[ln.account_id].append(ln)
            for aid, lns in by_acct.items():
                first_stmt = min(ln.as_of for ln in lns)
                rows = []
                for m in months:
                    end = min(add_months(m, 1) - timedelta(days=1), today)
                    start = m - timedelta(days=1)
                    if end < first_stmt:
                        rows.append(None)
                        continue
                    s0, _ = L.replay(lns, [p for p in pays if p.account_id == aid], max(start, first_stmt), plan["strategy"], plan["order"])
                    s1, applied = L.replay(lns, [p for p in pays if p.account_id == aid], end, plan["strategy"], plan["order"])
                    b0, b1 = sum(s.balance for s in s0), sum(s.balance for s in s1)
                    p0 = sum(s.principal for s in s0)
                    p1 = sum(s.principal for s in s1)
                    paid = sum(float(p.amount) for p in pays if p.account_id == aid and not p.ignored and m <= p.date <= end
                               and p.id in applied)
                    paid_int = sum(a["interest"] for pid, a in applied.items()
                                   if any(p.id == pid and m <= p.date <= end for p in pays))
                    interest = max(0.0, b1 - b0 + paid)
                    rows.append({"start": _r(b0), "end": _r(b1), "payments": _r(paid), "interest": _r(interest), "fees": 0.0,
                                 "new_charges": 0.0, "principal_paid": _r(max(0.0, p0 - p1)), "interest_paid": _r(paid_int),
                                 "estimated": False})
                out[aid] = rows
        finally:
            L.KIND.reset(tok)
    return out


def build(db: Session, months_back: int = 12, today: date | None = None) -> dict:
    today = today or date.today()
    this = today.replace(day=1)
    months = [add_months(this, -i) for i in range(months_back - 1, -1, -1)]
    accts = list(db.scalars(select(Account).where(account_clause(Account, "personal"), Account.hidden.is_(False),
                                                  Account.type.in_(("credit", "loan"))).order_by(Account.name)))
    tracked = _tracked(db, months, today)
    debts = []
    for a in accts:
        apr = float(a.interest_rate) if a.interest_rate is not None else None
        txs = list(db.scalars(select(Transaction).where(Transaction.account_id == a.id, Transaction.pending.is_(False),
                                                        Transaction.duplicate_of.is_(None),
                                                        Transaction.parent_id.is_(None),  # a split charge is one charge on the card
                                                        Transaction.posted >= months[0], Transaction.posted <= today)))
        rows = []
        for i, m in enumerate(months):
            if a.id in tracked:
                rows.append(tracked[a.id][i])
                continue
            end_day = min(add_months(m, 1) - timedelta(days=1), today)
            mt = [t for t in txs if m <= t.posted <= end_day]
            pay = sum(float(t.amount) for t in mt if t.amount > 0)
            text = lambda t: f"{t.payee or ''} {t.description or ''}"
            interest = sum(-float(t.amount) for t in mt if t.amount < 0 and INTEREST.search(text(t)))
            fees = sum(-float(t.amount) for t in mt if t.amount < 0 and not INTEREST.search(text(t)) and FEE.search(text(t)))
            new = sum(-float(t.amount) for t in mt if t.amount < 0) - interest - fees
            b0, b1 = _bal_at(db, a, m - timedelta(days=1)), _bal_at(db, a, end_day)
            est = False
            if a.type == "loan" and not interest:
                if b0 is not None and b1 is not None:
                    interest = max(0.0, b1 - b0 + pay - new)  # what the balance grew by besides new borrowing
                elif apr and (b0 or b1 or a.balance):
                    base = b0 if b0 is not None else (b1 if b1 is not None else abs(float(a.balance or 0)))
                    interest = base * apr / 100 / 12
                    est = True
            if not mt and b0 is None and b1 is None and not est:
                rows.append(None)
                continue
            principal = max(0.0, pay - interest - fees)
            rows.append({"start": _r(b0) if b0 is not None else None, "end": _r(b1) if b1 is not None else None,
                         "payments": _r(pay), "interest": _r(interest), "fees": _r(fees), "new_charges": _r(max(0.0, new)),
                         "principal_paid": _r(principal), "estimated": est})
        have = [r for r in rows if r]
        if not have and not a.balance:
            continue
        bal = abs(float(a.balance or 0))
        tot = {k: _r(sum(r[k] for r in have)) for k in ("payments", "interest", "fees", "new_charges", "principal_paid")}
        tot["interest_share"] = round(tot["interest"] / tot["payments"] * 100, 1) if tot["payments"] else None
        debts.append({"id": a.id, "name": a.label, "type": a.type, "kind": a.loan_kind or ("card" if a.type == "credit" else "loan"),
                      "apr": apr, "balance": _r(bal), "months": rows, "totals": tot,
                      "outlook": _outlook(bal, apr, _usual_payment(have, a)),
                      "tracked": a.id in tracked})
    # all debts together
    together = []
    for i, m in enumerate(months):
        rs = [d["months"][i] for d in debts if d["months"][i]]
        ends = [r["end"] for r in rs if r.get("end") is not None]
        together.append({"month": m.strftime("%Y-%m"), "label": m.strftime("%b"),
                         **{k: _r(sum(r[k] for r in rs)) for k in ("payments", "interest", "fees", "new_charges", "principal_paid")},
                         "balance": _r(sum(ends)) if ends else None})
    tp = sum(x["payments"] for x in together)
    ti = sum(x["interest"] for x in together)
    return {"months": together, "debts": debts,
            "totals": {"payments": _r(tp), "interest": _r(ti), "fees": _r(sum(x["fees"] for x in together)),
                       "principal_paid": _r(sum(x["principal_paid"] for x in together)),
                       "new_charges": _r(sum(x["new_charges"] for x in together)),
                       "interest_share": round(ti / tp * 100, 1) if tp else None,
                       "balance": _r(sum(d["balance"] for d in debts)),
                       "future_interest": _r(sum((d["outlook"] or {}).get("interest") or 0 for d in debts))}}


def _usual_payment(rows: list[dict], a: Account) -> float:
    pays = sorted(r["payments"] for r in rows[-6:] if r["payments"] > 0)
    if pays:
        return pays[len(pays) // 2]
    return float(a.monthly_payment or 0)


def _outlook(balance: float, apr: float | None, payment: float) -> dict | None:
    """Months to pay off and interest still to pay, paying `payment` a month at this APR."""
    if balance < 0.01:
        return {"months": 0, "interest": 0.0, "payment": _r(payment), "date": None}
    if not apr or payment <= 0:
        return {"months": None, "interest": None, "payment": _r(payment), "date": None,
                "note": "Needs the APR and a usual payment" if not apr else "No payments seen yet"}
    r = apr / 100 / 12
    if payment <= balance * r + 0.01:
        return {"months": None, "interest": None, "payment": _r(payment), "date": None,
                "note": "This payment only covers the interest, so the balance won't go down"}
    b, n, interest = balance, 0, 0.0
    while b > 0.005 and n < 600:
        i = b * r
        interest += i
        b = b + i - payment
        n += 1
    d = add_months(date.today().replace(day=1), n)
    return {"months": n, "interest": _r(interest), "payment": _r(payment), "date": d.strftime("%Y-%m")}
