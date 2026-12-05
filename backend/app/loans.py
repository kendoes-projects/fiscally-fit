"""Student loans: today's balances from a statement snapshot plus the payments since, and a payoff planner.

Federal student loans use simple daily interest: interest builds on the principal only (never on unpaid
interest), at rate / 365.25 per day, and each payment covers the unpaid interest before any principal.
Interest starts counting again on the day a payment posts. A loan's `as_of` date means "interest is
counted through the end of this day".
"""
import json
import re
from contextvars import ContextVar
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import settings_store
from .access import account_clause, owner
from .models import Account, Loan, LoanPayment, Transaction
from .stats import add_months

DAYS_PER_YEAR = 365.25
# Which Loans tab we're working on. Student loans (federal: rate / 365.25 per day) or an auto loan
# (simple daily interest at rate / 365, the way Capital One, Ally and most banks do it).
KIND: ContextVar[str] = ContextVar("loan_kind", default="student")
KINDS = ("student", "auto")


def days_year() -> float:
    return 365.0 if KIND.get() == "auto" else DAYS_PER_YEAR


def plan_key() -> str:
    return "auto_plan" if KIND.get() == "auto" else "loan_plan"
DUE_WINDOW = 31  # a payment made up to this many days before a due date counts toward it
MAX_MONTHS = 600


def r2(x: float) -> float:
    return round(x + 0.0, 2)


# ---------------------------------------------------------------- state

@dataclass
class LoanState:
    id: int
    name: str
    rate: float  # yearly %
    principal: float
    interest: float
    through: date  # interest counted through the end of this day
    payment: float
    next_due: date | None
    position: int
    start: date  # statement date: payments on or before it are already in the figures
    days: float = DAYS_PER_YEAR  # days in the interest year

    @property
    def balance(self) -> float:
        return self.principal + self.interest

    def accrue(self, to: date, rate: float | None = None) -> float:
        days = (to - self.through).days
        if days <= 0:
            return 0.0
        add = self.principal * (self.rate if rate is None else rate) / 100 * days / self.days
        self.interest += add
        self.through = to
        return add

    def pay(self, amount: float) -> tuple[float, float]:
        """Pay toward this loan: unpaid interest first, then principal. Returns (to interest, to principal)."""
        to_int = min(amount, self.interest)
        self.interest -= to_int
        to_pr = min(amount - to_int, self.principal)
        self.principal -= to_pr
        if self.principal < 0.005:
            self.principal = 0.0
        if self.interest < 0.005:
            self.interest = 0.0
        return to_int, to_pr


def _state(ln: Loan) -> LoanState:
    return LoanState(id=ln.id, name=ln.name, rate=float(ln.rate), principal=float(ln.principal),
                     interest=float(ln.interest or 0), through=ln.as_of, payment=float(ln.payment or 0),
                     next_due=ln.next_due, position=ln.position or 0, start=ln.as_of, days=days_year())


def order_for(states: list[LoanState], strategy: str, custom: list[int] | None = None) -> list[LoanState]:
    """The order extra money goes to loans."""
    live = [s for s in states if s.balance > 0.005]
    if strategy == "snowball":
        return sorted(live, key=lambda s: (s.balance, -s.rate, s.position))
    if strategy == "custom" and custom:
        idx = {lid: i for i, lid in enumerate(custom)}
        return sorted(live, key=lambda s: (idx.get(s.id, 10**6), -s.rate, s.balance))
    return sorted(live, key=lambda s: (-s.rate, s.balance, s.position))  # avalanche: highest rate first


def _spend(order: list[LoanState], amount: float, alloc: dict[int, list[float]]) -> float:
    for s in order:
        if amount <= 0.004:
            break
        i, p = s.pay(amount)
        amount -= i + p
        a = alloc.setdefault(s.id, [0.0, 0.0])
        a[0] += i
        a[1] += p
    return amount


def apply_payment(states: list[LoanState], day: date, amount: float, strategy: str = "avalanche",
                  custom: list[int] | None = None) -> dict:
    """Apply a real payment the way a servicer does: each due loan gets its regular payment (shared out in
    proportion if the payment is short), interest first; anything extra goes to loans in the plan's order."""
    elig = [s for s in states if s.start < day and s.balance > 0.005]
    for s in elig:
        s.accrue(day - timedelta(days=1))
    alloc: dict[int, list[float]] = {}
    due = [s for s in elig if s.next_due is not None and s.next_due <= day + timedelta(days=DUE_WINDOW)]
    need = {s.id: min(s.payment, s.balance) for s in due}
    total_need = sum(need.values())
    left = amount
    if total_need > 0:
        share = min(1.0, amount / total_need)
        for s in due:
            give = need[s.id] * share
            i, p = s.pay(give)
            left -= i + p
            a = alloc.setdefault(s.id, [0.0, 0.0])
            a[0] += i
            a[1] += p
            if share >= 0.999 and s.next_due is not None:
                s.next_due = add_months(s.next_due, 1)
    if left > 0.004:
        left = _spend(order_for(elig, strategy, custom), left, alloc)
    return {"date": day.isoformat(), "amount": r2(amount), "unused": r2(max(0.0, left)),
            "interest": r2(sum(a[0] for a in alloc.values())), "principal": r2(sum(a[1] for a in alloc.values())),
            "loans": {lid: {"interest": r2(a[0]), "principal": r2(a[1])} for lid, a in alloc.items()}}


def replay(loans: list[Loan], payments: list[LoanPayment], upto: date, strategy: str = "avalanche",
           custom: list[int] | None = None) -> tuple[list[LoanState], dict[int, dict]]:
    """Loans as of the end of `upto`: statement figures, plus every payment since, plus interest since."""
    states = [_state(ln) for ln in loans]
    applied: dict[int, dict] = {}
    for p in sorted(payments, key=lambda p: (p.date, p.id or 0)):
        if p.ignored or p.date > upto:
            continue
        if not any(s.start < p.date for s in states):
            continue  # already counted in the statement figures
        applied[p.id] = apply_payment(states, p.date, float(p.amount), strategy, custom)
    for s in states:
        if s.balance > 0.005:
            s.accrue(upto)
    return states, applied


# ---------------------------------------------------------------- plan settings

DEFAULT_PLAN = {"extra": 0.0, "strategy": "avalanche", "order": [], "rollover": True, "lumps": [],
                "target": None, "discount": {"enabled": False, "pct": 1.0, "until": "2028-06-30", "after_pct": 0.25}}


def get_plan(db: Session) -> dict:
    raw = settings_store.get(db, plan_key())
    plan = json.loads(json.dumps(DEFAULT_PLAN))
    if raw:
        try:
            saved = json.loads(raw)
            plan.update({k: v for k, v in saved.items() if k in DEFAULT_PLAN and k != "discount"})
            plan["discount"].update(saved.get("discount") or {})
        except ValueError:
            pass
    return plan


def save_plan(db: Session, plan: dict) -> dict:
    clean = get_plan(db)
    if "extra" in plan:
        clean["extra"] = max(0.0, round(float(plan["extra"] or 0), 2))
    if plan.get("strategy") in ("avalanche", "snowball", "custom"):
        clean["strategy"] = plan["strategy"]
    if isinstance(plan.get("order"), list):
        clean["order"] = [int(i) for i in plan["order"]]
    if "rollover" in plan:
        clean["rollover"] = bool(plan["rollover"])
    if isinstance(plan.get("lumps"), list):
        lumps = []
        for lp in plan["lumps"]:
            try:
                d = date.fromisoformat(str(lp.get("date"))[:10])
                amt = round(float(lp.get("amount") or 0), 2)
            except (ValueError, TypeError):
                continue
            if amt > 0:
                lumps.append({"date": d.isoformat(), "amount": amt, "note": str(lp.get("note") or "")[:80]})
        clean["lumps"] = sorted(lumps, key=lambda x: x["date"])
    if "target" in plan:
        t = plan["target"]
        clean["target"] = t if isinstance(t, str) and re.fullmatch(r"\d{4}-\d{2}", t) else None
    if isinstance(plan.get("discount"), dict):
        d = plan["discount"]
        disc = clean["discount"]
        if "enabled" in d:
            disc["enabled"] = bool(d["enabled"])
        for k in ("pct", "after_pct"):
            if k in d:
                disc[k] = max(0.0, min(5.0, float(d[k] or 0)))
        if d.get("until"):
            disc["until"] = date.fromisoformat(str(d["until"])[:10]).isoformat()
    settings_store.put(db, plan_key(), json.dumps(clean))
    db.commit()
    return clean


# ---------------------------------------------------------------- simulation

def _rate_cut(disc: dict | None):
    if not disc or not disc.get("enabled"):
        return None
    until = date.fromisoformat(disc["until"])
    return until, float(disc.get("pct") or 0), float(disc.get("after_pct") or 0)


def _accrue_with_cut(s: LoanState, to: date, cut) -> float:
    if cut is None:
        return s.accrue(to)
    until, pct, after = cut
    got = 0.0
    if s.through < until:
        got += s.accrue(min(to, until), max(0.0, s.rate - pct))
    if to > s.through:
        got += s.accrue(to, max(0.0, s.rate - after))
    return got


def simulate(start: list[LoanState], today: date, *, extra: float = 0.0, strategy: str = "avalanche",
             custom: list[int] | None = None, rollover: bool = True, lumps: list[dict] | None = None,
             discount: dict | None = None, detail: bool = True) -> dict:
    """Month by month from the next due date: each due loan gets its regular payment (interest first);
    `extra`, lump sums and (with rollover) the payments of loans already paid off go to the plan's order."""
    states = [replace(s) for s in start if s.balance > 0.005]
    if not states:
        return {"months": 0, "payoff": None, "total_interest": 0.0, "total_paid": 0.0, "rows": [], "loans": {}}
    for s in states:
        if s.through < today:
            s.accrue(today)
    cut = _rate_cut(discount)
    upcoming = [s.next_due for s in states if s.next_due and s.next_due > today]
    days = [d.day for d in upcoming] or [today.day]
    pay_day = max(set(days), key=days.count)
    first = min(upcoming) if upcoming else today + timedelta(days=1)
    if first.day != pay_day:
        first = first.replace(day=min(pay_day, 28))
    lumps = sorted(lumps or [], key=lambda x: x["date"])
    lump_i = 0
    original = {s.id: s.payment for s in states}
    starts = {s.id: s.next_due for s in states}
    paid_off: dict[int, str] = {}
    rows, total_int, total_paid = [], 0.0, 0.0
    prev = today
    k = 0
    while any(s.balance > 0.005 for s in states) and k < MAX_MONTHS:
        d = add_months(first, k)
        k += 1
        month_int = sum(_accrue_with_cut(s, d - timedelta(days=1), cut) for s in states if s.balance > 0.005)
        due = [s for s in states if s.balance > 0.005 and s.next_due is not None and s.next_due <= d]
        alloc: dict[int, list[float]] = {}
        required = 0.0
        for s in due:
            give = min(s.payment, s.balance)
            i, p = s.pay(give)
            required += i + p
            a = alloc.setdefault(s.id, [0.0, 0.0])
            a[0] += i
            a[1] += p
            s.next_due = add_months(s.next_due, 1) if s.next_due else None
        pot = extra
        lump_now = 0.0
        while lump_i < len(lumps) and lumps[lump_i]["date"] <= d.isoformat():
            if lumps[lump_i]["date"] > prev.isoformat() or k == 1:
                lump_now += float(lumps[lump_i]["amount"])
            lump_i += 1
        pot += lump_now
        if rollover:
            pot += sum(original[lid] for lid in paid_off if starts.get(lid) is None or starts[lid] <= d)
        spent_extra = 0.0
        if pot > 0.004:
            left = _spend(order_for(states, strategy, custom), pot, alloc)
            spent_extra = pot - left
        for s in states:
            if s.balance <= 0.005 and s.id not in paid_off:
                paid_off[s.id] = d.isoformat()[:7]
        paid = required + spent_extra
        total_paid += paid
        interest_paid = sum(a[0] for a in alloc.values())
        total_int += month_int
        if detail:
            rows.append({"date": d.isoformat(), "payment": r2(paid), "interest": r2(interest_paid),
                         "principal": r2(paid - interest_paid), "accrued": r2(month_int), "lump": r2(lump_now),
                         "balance": r2(sum(s.balance for s in states)),
                         "paid_off": [s.name for s in states if paid_off.get(s.id) == d.isoformat()[:7]
                                      and s.balance <= 0.005 and alloc.get(s.id)]})
        prev = d
    stuck = any(s.balance > 0.005 for s in states)
    last = add_months(first, k - 1)
    return {"months": None if stuck else k, "payoff": None if stuck else last.isoformat()[:7],
            "first_payment": first.isoformat(), "total_interest": r2(total_int), "total_paid": r2(total_paid),
            "rows": rows, "loans": paid_off}


def extra_for_target(start: list[LoanState], today: date, target: str, **kw) -> float | None:
    """The smallest extra monthly amount that pays everything off by the end of `target` (YYYY-MM)."""
    def done_by(extra: float) -> bool:
        r = simulate(start, today, extra=extra, detail=False, **kw)
        return r["payoff"] is not None and r["payoff"] <= target
    if done_by(0.0):
        return 0.0
    hi = sum(s.balance for s in start) + 1
    if not done_by(hi):
        return None
    lo = 0.0
    for _ in range(40):
        mid = (lo + hi) / 2
        lo, hi = (lo, mid) if done_by(mid) else (mid, hi)
    return float(-(-hi // 1))  # whole dollars, rounded up


# ---------------------------------------------------------------- database side

def _kind_clause():
    if KIND.get() == "auto":
        return Account.loan_kind == "auto"
    return or_(Account.loan_kind.is_(None), Account.loan_kind == "student")


def loan_accounts(db: Session) -> list[Account]:
    ids = select(Loan.account_id).distinct()
    return list(db.scalars(select(Account).where(account_clause(Account, "personal"), Account.id.in_(ids), _kind_clause())
                           .order_by(Account.id)))


def _loans(db: Session, acct_ids: list[int]) -> list[Loan]:
    if not acct_ids:
        return []
    return list(db.scalars(select(Loan).where(Loan.account_id.in_(acct_ids)).order_by(Loan.position, Loan.id)))


def _payments(db: Session, acct_ids: list[int]) -> list[LoanPayment]:
    if not acct_ids:
        return []
    return list(db.scalars(select(LoanPayment).where(LoanPayment.account_id.in_(acct_ids))
                           .order_by(LoanPayment.date, LoanPayment.id)))


def _words(acct: Account) -> list[str]:
    raw = acct.payment_match if acct.payment_match is not None else (acct.institution or acct.name)
    return [w.strip() for w in (raw or "").split(",") if len(w.strip()) >= 3]


def detect_payments(db: Session) -> int:
    """Find payments to each loan servicer in your bank accounts since the statement date."""
    added = 0
    for acct in loan_accounts(db):
        words = _words(acct)
        loans = _loans(db, [acct.id])
        if not words or not loans:
            continue
        since = min(ln.as_of for ln in loans)
        seen = set(db.scalars(select(LoanPayment.transaction_id).where(LoanPayment.transaction_id.is_not(None))))
        match = or_(*[or_(Transaction.payee.ilike(f"%{w}%"), Transaction.description.ilike(f"%{w}%")) for w in words])
        q = (select(Transaction).join(Account, Transaction.account_id == Account.id)
             .where(account_clause(Account, "personal"), Account.id != acct.id, Transaction.amount < 0,
                    Transaction.pending.is_(False), Transaction.duplicate_of.is_(None), Transaction.posted > since, match))
        for t in db.scalars(q):
            if t.id in seen:
                continue
            db.add(LoanPayment(account_id=acct.id, transaction_id=t.id, date=t.posted, amount=-t.amount,
                               source="bank", note=t.payee or t.description))
            added += 1
    if added:
        db.commit()
    return added


def refresh(db: Session, today: date | None = None) -> None:
    """Keep each loan account's balance (and so net worth) current, including the interest built up so far."""
    from .sync import snapshot

    today = today or date.today()
    plan = get_plan(db)
    for acct in loan_accounts(db):
        loans = _loans(db, [acct.id])
        states, _ = replay(loans, _payments(db, [acct.id]), today, plan["strategy"], plan["order"])
        bal = Decimal(str(r2(sum(s.balance for s in states))))
        principal = sum(s.principal for s in states)
        if not acct.simplefin_id:  # a loan your bank also reports keeps the bank's balance
            acct.balance = bal
            acct.balance_date = today
            snapshot(db, acct, today, bal)
        acct.monthly_payment = Decimal(str(r2(sum(s.payment for s in states if s.balance > 0.005))))
        if principal > 0:
            acct.interest_rate = Decimal(str(round(sum(s.principal * s.rate for s in states) / principal, 3)))
    db.commit()


def ensure_account(db: Session, name: str = "Student loans") -> Account:
    for a in loan_accounts(db):
        if (a.institution or a.name).lower() == name.lower():
            return a
    a = db.scalar(select(Account).where(account_clause(Account, "personal"), Account.type == "loan",
                                        Account.name == name))
    if a is None:
        a = Account(name=name, institution=name, book="personal", owner_id=owner(), type="loan", is_manual=True,
                    balance=Decimal("0"), payment_match=name.lower())
        db.add(a)
        db.flush()
    if KIND.get() == "auto":
        a.loan_kind = "auto"
    return a


def link_account(db: Session, acct: Account) -> Account:
    """Track loans on an account you already have (e.g. the car loan your bank or an import brought in)."""
    if KIND.get() == "auto":
        acct.loan_kind = "auto"
    if acct.payment_match is None:
        base = acct.institution if acct.institution and "csv" not in acct.institution.lower() else acct.name
        base = re.sub(r"[•*#]+\s*\d+", "", base or "").strip().lower()
        if KIND.get() == "auto" and "auto" not in base:
            base += " auto"  # "capital one auto", so the same bank's credit card payments aren't counted
        acct.payment_match = base[:120]
    return acct


def other_loan_accounts(db: Session) -> list[dict]:
    """Loan accounts you could track on this tab: loan-type accounts not tracked on another tab."""
    tracked = {a.id for a in loan_accounts(db)}
    out = []
    for a in db.scalars(select(Account).where(account_clause(Account, "personal"), Account.type == "loan").order_by(Account.name)):
        if a.id in tracked:
            continue
        other = db.scalar(select(Loan.id).where(Loan.account_id == a.id).limit(1))
        if other is not None and (a.loan_kind or "student") != KIND.get():
            continue
        out.append({"id": a.id, "name": a.label, "balance": float(a.balance or 0), "bank": bool(a.simplefin_id)})
    return out


def overview(db: Session, today: date | None = None) -> dict:
    today = today or date.today()
    plan = get_plan(db)
    accts = loan_accounts(db)
    ids = [a.id for a in accts]
    loans = _loans(db, ids)
    pays = _payments(db, ids)
    states, applied = replay(loans, pays, today, plan["strategy"], plan["order"])
    by_id = {ln.id: ln for ln in loans}
    rows = []
    for s in states:
        ln = by_id[s.id]
        daily = s.principal * s.rate / 100 / s.days
        rows.append({"id": s.id, "account_id": ln.account_id, "name": s.name, "loan_type": ln.loan_type,
                     "status": ln.status, "rate": s.rate, "principal": r2(s.principal), "interest": r2(s.interest),
                     "balance": r2(s.balance), "daily_interest": round(daily, 4), "payment": r2(s.payment),
                     "next_due": s.next_due.isoformat() if s.next_due else None, "position": s.position,
                     "statement": {"date": ln.as_of.isoformat(), "principal": float(ln.principal),
                                   "interest": float(ln.interest or 0), "next_due": ln.next_due.isoformat() if ln.next_due else None}})
    principal = sum(s.principal for s in states)
    daily = sum(s.principal * s.rate / 100 / s.days for s in states)
    dy = days_year()
    names = {ln.id: ln.name for ln in loans}
    pay_rows = []
    for p in sorted(pays, key=lambda p: (p.date, p.id), reverse=True)[:60]:
        a = applied.get(p.id)
        pay_rows.append({"id": p.id, "account_id": p.account_id, "date": p.date.isoformat(), "amount": float(p.amount),
                         "transaction_id": p.transaction_id,
                         "source": p.source, "note": p.note, "ignored": p.ignored,
                         "counted": a is not None,
                         "interest": a["interest"] if a else None, "principal": a["principal"] if a else None,
                         "split": [{"name": names.get(lid, "?"), **v} for lid, v in (a["loans"].items() if a else [])]})
    upcoming = [s.next_due for s in states if s.next_due and s.balance > 0.005]
    next_date = min(upcoming) if upcoming else None
    due_next = sum(min(s.payment, s.balance) for s in states if s.next_due == next_date) if next_date else 0
    return {
        "today": today.isoformat(), "kind": KIND.get(), "days_year": days_year(),
        "other_accounts": other_loan_accounts(db),
        "accounts": [{"id": a.id, "name": a.label, "match": a.payment_match if a.payment_match is not None else "",
                      "statement_date": min((ln.as_of for ln in loans if ln.account_id == a.id), default=None).isoformat()
                      if any(ln.account_id == a.id for ln in loans) else None} for a in accts],
        "loans": rows,
        "totals": {"principal": r2(principal), "interest": r2(sum(s.interest for s in states)),
                   "balance": r2(sum(s.balance for s in states)), "daily_interest": round(daily, 2),
                   "monthly_interest": r2(daily * dy / 12), "yearly_interest": r2(daily * dy),
                   "rate": round(sum(s.principal * s.rate for s in states) / principal, 3) if principal else None,
                   "payment": r2(sum(s.payment for s in states if s.balance > 0.005)),
                   "next_due": next_date.isoformat() if next_date else None, "due_next": r2(due_next)},
        "payments": pay_rows,
        "plan": plan,
    }


def plan_result(db: Session, plan: dict | None = None, today: date | None = None) -> dict:
    today = today or date.today()
    plan = plan or get_plan(db)
    ids = [a.id for a in loan_accounts(db)]
    loans = _loans(db, ids)
    states, _ = replay(loans, _payments(db, ids), today, plan["strategy"], plan["order"])
    states = [s for s in states if s.balance > 0.005]
    if not states:
        return {"plan": plan, "baseline": None, "result": None, "series": [], "loans": []}
    kw = dict(strategy=plan["strategy"], custom=plan["order"], rollover=plan["rollover"],
              lumps=plan["lumps"], discount=plan["discount"])
    baseline = simulate(states, today, rollover=False)
    needed = extra_for_target(states, today, plan["target"], **kw) if plan["target"] else None
    extra = plan["extra"]
    result = simulate(states, today, extra=extra, **kw)
    # chart: balance at each payment date, both ways
    b_rows, p_rows = baseline["rows"], result["rows"]
    series = []
    for i in range(max(len(b_rows), len(p_rows))):
        row = b_rows[i] if i < len(b_rows) else p_rows[i]
        series.append({"date": row["date"], "label": date.fromisoformat(row["date"]).strftime("%b %Y"),
                       "standard": b_rows[i]["balance"] if i < len(b_rows) else 0.0,
                       "plan": p_rows[i]["balance"] if i < len(p_rows) else 0.0})
    order = order_for(states, plan["strategy"], plan["order"])
    return {
        "plan": plan,
        "needed_extra": needed,
        "required": r2(sum(s.payment for s in states)),
        "baseline": {k: baseline[k] for k in ("months", "payoff", "total_interest", "total_paid", "first_payment")},
        "result": {k: result[k] for k in ("months", "payoff", "total_interest", "total_paid", "first_payment")},
        "saved_interest": r2(baseline["total_interest"] - result["total_interest"]),
        "months_sooner": (baseline["months"] - result["months"]) if baseline["months"] and result["months"] else None,
        "rows": result["rows"],
        "series": series,
        "loans": [{"id": s.id, "name": s.name, "rate": s.rate, "balance": r2(s.balance),
                   "standard": baseline["loans"].get(s.id), "plan": result["loans"].get(s.id)} for s in order],
    }


# ---------------------------------------------------------------- statement import

_MONEY = r"\$?\s*([\d,]+\.\d{2})"


def _num(s: str) -> float:
    return float(s.replace(",", "").replace("$", "").strip())


def _mdy(s: str) -> date:
    m, d, y = s.split("/")
    return date(int(y), int(m), int(d))


def parse_nelnet(text: str) -> dict:
    """Read the 'My Loans' account-details page from Nelnet (saved as a PDF, or its copied text)."""
    text = text.replace(" ", " ")
    parts = re.split(r"\bGroup:\s*([A-Z0-9]{1,6})\b", text)
    loans = []
    as_of = None
    for i in range(1, len(parts) - 1, 2):
        name, body = parts[i], parts[i + 1]

        def grab(label, pat=_MONEY, body=body):
            m = re.search(label + r"[\s:]*" + pat, body, re.S | re.I)
            return m.group(1) if m else None

        principal = grab(r"Principal Balance")
        rate = grab(r"Interest Rate", r"([\d.]+)\s*%")
        if principal is None or rate is None:
            continue
        thru = re.search(r"Unpaid Accrued Interest\s*Through\s*(\d{1,2}/\d{1,2}/\d{4})\s*:?\s*\$?\s*([\d,]+\.\d{2})", body, re.S | re.I)
        due = grab(r"Due Date", r"(\d{1,2}/\d{1,2}/\d{4})")
        regular = grab(r"Regular Monthly Payment\s*Amount")
        current = grab(r"Current Amount Due")
        loans.append({
            "name": name,
            "loan_type": (grab(r"Loan Type", r"([A-Z][A-Z .\-/]+?)\s*(?:\n|Status)") or "").strip().title() or None,
            "status": (grab(r"Status", r"([A-Z][A-Za-z ]+?)\s*(?:\n|Repayment Plan)") or "").strip().title() or None,
            "rate": float(rate),
            "principal": _num(principal),
            "interest": _num(thru.group(2)) if thru else 0.0,
            "as_of": _mdy(thru.group(1)).isoformat() if thru else None,
            "payment": _num(regular) if regular else (_num(current) if current else 0.0),
            "next_due": _mdy(due).isoformat() if due else None,
        })
        if thru and as_of is None:
            as_of = _mdy(thru.group(1)).isoformat()
    for ln in loans:
        ln["as_of"] = ln["as_of"] or as_of
    servicer = "Nelnet" if re.search(r"nelnet", text, re.I) else None
    return {"servicer": servicer, "as_of": as_of, "loans": loans}


def pdf_text(data: bytes) -> str:
    import io

    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    return "\n".join((p.extract_text() or "") for p in reader.pages)


def save_statement(db: Session, account: Account, loans: list[dict], replace_all: bool = True) -> list[Loan]:
    """Use these statement figures from now on. Loans matched by name are updated; with replace_all, loans
    missing from the statement are removed (paid off or moved)."""
    existing = {ln.name: ln for ln in _loans(db, [account.id])}
    keep = set()
    out = []
    for i, d in enumerate(loans):
        ln = existing.get(d["name"]) or Loan(account_id=account.id, name=d["name"])
        ln.loan_type = d.get("loan_type")
        ln.status = d.get("status")
        ln.rate = Decimal(str(d["rate"]))
        ln.principal = Decimal(str(d["principal"]))
        ln.interest = Decimal(str(d.get("interest") or 0))
        ln.as_of = date.fromisoformat(d["as_of"]) if isinstance(d["as_of"], str) else d["as_of"]
        ln.payment = Decimal(str(d.get("payment") or 0))
        nd = d.get("next_due")
        ln.next_due = (date.fromisoformat(nd) if isinstance(nd, str) else nd) if nd else None
        if ln.position is None:
            ln.position = i
        if ln.id is None:
            db.add(ln)
        keep.add(d["name"])
        out.append(ln)
    if replace_all:
        for name, ln in existing.items():
            if name not in keep:
                db.delete(ln)
    db.flush()
    from .sync import snapshot

    if out:
        first = min(ln.as_of for ln in out)
        snapshot(db, account, first, Decimal(str(r2(sum(float(ln.principal) + float(ln.interest) for ln in out)))))
    db.commit()
    return out
