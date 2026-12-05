"""Privacy filter for AI requests.

Before text goes to an AI model, personal details are swapped for stand-ins, and money amounts are disguised;
the model's answer is translated back before you see it. Nothing is stored: the swap table lives only for the one
request.

What gets swapped
  * People: every Fiscally Fit user's name (and the House names), the person on the other end of a Zelle / Venmo /
    Cash App / PayPal payment, and any extra words you list (your town, your employer…) -> PERSON_A, PLACE_1…
  * Your account names -> ACCOUNT_1, ACCOUNT_2… (kind kept: "ACCOUNT_1 (credit card)" when it is useful).
  * Card / account endings ("••1234", "x1234", "ending in 1234"), long numbers (5+ digits: reference, account,
    phone numbers), e-mail addresses, phone numbers, street addresses, Social Security-style numbers.
  * Money: every "$" amount is multiplied by one secret number picked fresh for each request (somewhere between
    0.70 and 1.40, never close to 1). Comparisons, percentages and "this went up" all still hold, but the model never
    sees what you actually spend. Amounts in the reply are divided back.

What stays: store / payee names (needed to sort charges), category names, dates, and percentages.
Receipt photos sent to a hosted model can't be filtered (they are pictures); a local model keeps them at home."""
import json
import random
import re
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import settings_store

MODES = ("cloud", "all", "off")  # filter hosted-model requests only (default), every request, or none
MONEY_KEYS = {"monthly", "amount", "total", "price", "savings", "spent", "limit"}

MONEY = re.compile(r"(?P<pre>[+-]?)\$(?P<sign>[+-]?)\s?(?P<num>\d[\d,]*(?:\.\d+)?|\.\d+)")
LAST4 = re.compile(r"(?:(?:••|\*{2,}|x{1,4}|X{1,4}|#|ending(?: in)?|acct\.?|account|card)\s?)(\d{4})\b")
LONGNUM = re.compile(r"(?<![\w.$\[])\d{5,}(?![\w.\]:])")  # not [12345] / 12345: (Fiscally Fit's own row ids)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE = re.compile(r"(?<!\d)(?:\+?1[\s.-]?)?\(?\d{3}\)?[\s.-]\d{3}[\s.-]\d{4}(?!\d)")
SSN = re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)")
STREET = re.compile(r"\b\d{1,5}\s+(?:[A-Z][a-z]+\s){1,3}(?:St|Street|Ave|Avenue|Rd|Road|Dr|Drive|Ln|Lane|Blvd|Way|Ct|Court|Pl|Place|Ter|Circle|Cir)\b\.?",
                    re.IGNORECASE)
P2P = re.compile(r"\b(ZELLE|VENMO|CASH ?APP|PAYPAL|APPLE CASH)\b(\s*(?:\*|TO|FROM|PAYMENT TO|PAYMENT FROM|TRANSFER TO|TRANSFER FROM)?\s*)"
                 r"([A-Za-z][A-Za-z'.-]+(?:\s[A-Za-z][A-Za-z'.-]+){1,2})", re.IGNORECASE)
P2P_SKIP = {"payment", "transfer", "inst", "xfer", "web", "id", "online", "from", "to", "debit", "credit"}


def settings(db: Session) -> dict:
    mode = settings_store.get(db, "ai_privacy") or "cloud"
    words = [w.strip() for w in (settings_store.get(db, "ai_privacy_words") or "").split(",") if w.strip()]
    return {"mode": mode if mode in MODES else "cloud", "amounts": (settings_store.get(db, "ai_privacy_amounts") or "true") == "true",
            "words": words}


def save(db: Session, mode: str | None = None, amounts: bool | None = None, words: list[str] | str | None = None) -> dict:
    if mode in MODES:
        settings_store.put(db, "ai_privacy", mode)
    if amounts is not None:
        settings_store.put(db, "ai_privacy_amounts", "true" if amounts else "false")
    if words is not None:
        if isinstance(words, str):
            words = words.split(",")
        settings_store.put(db, "ai_privacy_words", ", ".join(w.strip() for w in words if w.strip())[:1000])
    db.commit()
    return settings(db)


def applies(db: Session, cloud: bool) -> bool:
    m = settings(db)["mode"]
    return m == "all" or (m == "cloud" and cloud)


class Mask:
    """One request's swap table. hide() on everything sent; show() / show_json() on what comes back."""

    def __init__(self, db: Session | None = None, amounts: bool = True, words: list[str] | None = None,
                 names: list[str] | None = None, accounts: list[tuple[str, str]] | None = None, factor: float | None = None):
        self.map: dict[str, str] = {}  # stand-in -> original
        self.back: dict[str, str] = {}  # original (lower) -> stand-in
        self.counts: dict[str, int] = {}
        if factor is None:
            factor = random.choice([random.uniform(0.70, 0.92), random.uniform(1.08, 1.40)])
        self.factor = Decimal(str(round(factor, 4))) if amounts else Decimal(1)
        names, accounts, words = list(names or []), list(accounts or []), list(words or [])
        if db is not None:
            s = settings(db)
            words += s["words"]
            names += _people(db)
            accounts += _accounts(db)
        # longest first so "Alex Rivera" is swapped before "Alex"
        self.terms: list[tuple[re.Pattern, str]] = []
        for label, kind in sorted(accounts, key=lambda x: -len(x[0])):
            self._term(label, "ACCOUNT", kind)
        for n in sorted({n for n in names if n and len(n) >= 3}, key=len, reverse=True):
            self._term(n, "PERSON")
        for w in sorted({w for w in words if len(w) >= 2}, key=len, reverse=True):
            self._term(w, "PLACE")

    # --- the swap table ---
    def _new(self, kind: str, original: str) -> str:
        key = original.strip().lower()
        if key in self.back:
            return self.back[key]
        n = self.counts.get(kind, 0)
        self.counts[kind] = n + 1
        tag = f"{kind}_{chr(65 + n) if kind == 'PERSON' and n < 26 else n + 1}"
        self.map[tag], self.back[key] = original.strip(), tag
        return tag

    def _term(self, text: str, kind: str, note: str = "") -> None:
        text = (text or "").strip()
        if len(text) < 2:
            return
        tag = self._new(kind, text)
        if note:
            self.map[tag + "_note"] = note
        self.terms.append((re.compile(r"(?<![\w])" + re.escape(text) + r"(?![\w])", re.IGNORECASE), tag))

    # --- going out ---
    def hide(self, text: str | None) -> str:
        if not text:
            return text or ""
        if self.factor != 1:
            text = MONEY.sub(self._scale, text)
        for pat, tag in self.terms:
            text = pat.sub(tag, text)
        text = P2P.sub(self._p2p, text)
        text = EMAIL.sub(lambda m: self._new("EMAIL", m.group(0)), text)
        text = SSN.sub(lambda m: self._new("IDNUMBER", m.group(0)), text)
        text = PHONE.sub(lambda m: self._new("PHONE", m.group(0)), text)
        text = STREET.sub(lambda m: self._new("ADDRESS", m.group(0)), text)
        text = LAST4.sub(lambda m: m.group(0)[: m.start(1) - m.start(0)] + self._new("ENDING", m.group(1)), text)
        text = LONGNUM.sub(lambda m: self._new("NUMBER", m.group(0)), text)
        return text

    def _p2p(self, m: re.Match) -> str:
        who = m.group(3)
        first = who.split()[0].lower()
        if first in P2P_SKIP or who.upper().startswith(("PERSON_", "ACCOUNT_", "PLACE_")):
            return m.group(0)
        return m.group(1) + m.group(2) + self._new("PERSON", who)

    def _scale(self, m: re.Match) -> str:
        num = Decimal(m.group("num").replace(",", ""))
        v = (num * self.factor).quantize(Decimal("0.01"))
        return f"{m.group('pre')}${m.group('sign')}{v:,.2f}"

    # --- coming back ---
    TAG = re.compile(r"\[?\b(PERSON_[A-Z]|(?:ACCOUNT|PLACE|EMAIL|IDNUMBER|PHONE|ADDRESS|ENDING|NUMBER)_\d+)\b\]?")

    def show(self, text: str | None) -> str:
        if not text:
            return text or ""
        if self.factor != 1:
            text = MONEY.sub(self._unscale, text)
        return self.TAG.sub(lambda m: self.map.get(m.group(1), m.group(0)), text)

    def _unscale(self, m: re.Match) -> str:
        num = Decimal(m.group("num").replace(",", ""))
        v = (num / self.factor).quantize(Decimal("0.01"))
        return f"{m.group('pre')}${m.group('sign')}{v:,.2f}"

    def show_json(self, raw: str) -> str:
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            return self.show(raw)
        return json.dumps(self._walk(data, None))

    def _walk(self, x, key):
        if isinstance(x, dict):
            return {k: self._walk(v, k) for k, v in x.items()}
        if isinstance(x, list):
            return [self._walk(v, key) for v in x]
        if isinstance(x, str):
            return self.show(x)
        if isinstance(x, (int, float)) and not isinstance(x, bool) and key in MONEY_KEYS and self.factor != 1:
            return round(float(Decimal(str(x)) / self.factor), 2)
        return x

    def summary(self) -> dict:
        kinds: dict[str, int] = {}
        for tag in self.map:
            if not tag.endswith("_note"):
                k = tag.rsplit("_", 1)[0]
                kinds[k] = kinds.get(k, 0) + 1
        return {"swapped": kinds, "amounts_disguised": self.factor != 1}


def _people(db: Session) -> list[str]:
    from .house import people
    from .models import ShareLink, User
    out = []
    for u in db.scalars(select(User)):
        for n in (u.display_name, u.username):
            if n:
                out.append(n)
                out += [p for p in re.split(r"[\s_.-]+", n) if len(p) >= 3 and p.lower() not in {"the", "and", "admin"}]
    p = people()
    out += [p["a"], p["b"]]
    out += [s.label for s in db.scalars(select(ShareLink)) if s.label]
    return out


ACCOUNT_KIND = {"checking": "checking account", "savings": "savings account", "credit": "credit card", "loan": "loan",
                "investment": "investment account"}


def _accounts(db: Session) -> list[tuple[str, str]]:
    from .models import Account
    out = []
    for a in db.scalars(select(Account)):
        kind = ACCOUNT_KIND.get(a.type, a.type)
        for label in {a.display_name, a.name}:
            if label and len(label) >= 4 and label.lower() not in {"checking", "savings", "credit card", "account", "ledger"}:
                out.append((label, kind))
    return out


def for_request(db: Session, cloud: bool) -> Mask | None:
    """The mask to use for one AI request, or None when the filter is off for this kind of model."""
    if not applies(db, cloud):
        return None
    s = settings(db)
    return Mask(db, amounts=s["amounts"])


def preview(db: Session) -> dict:
    """What the model would see for a few of your recent charges, next to what you see."""
    from .access import account_clause
    from .house import people
    from .models import Account, Transaction
    rows = list(db.scalars(select(Transaction).join(Account).where(account_clause(Account), Transaction.duplicate_of.is_(None))
                           .order_by(Transaction.posted.desc()).limit(8)))
    p = people()
    lines = [f"{p['a']} and {p['b']} split the House bills."]
    lines += [f"{t.posted:%Y-%m-%d} {'-' if t.amount < 0 else '+'}${abs(t.amount):,.2f} {t.description or t.payee} "
              f"[{t.account.label if t.account else ''}]" for t in rows]
    before = "\n".join(lines)
    s = settings(db)
    m = Mask(db, amounts=s["amounts"])
    return {"before": before, "after": m.hide(before), **m.summary(), "mode": s["mode"]}
