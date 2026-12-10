"""Made-up example data: two people sharing a household, about seven months of everyday money.

Used for the demo mode (DEMO_MODE=true on an empty database), for screenshots, and by the test suite.
Everything here is invented — names, banks, amounts — and it is generated the same way every time (fixed seed),
relative to today so the current month always has activity."""
import random
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import house, security
from .models import Account, BalanceSnapshot, Budget, Category, Chore, Goal, InvestmentFlow, Item, SetAside, Transaction, User
from .seed import seed_categories, seed_personal

DEMO_PASSWORD = "demo-password"
D = Decimal


def _month_start(d: date, back: int = 0) -> date:
    n = d.year * 12 + (d.month - 1) - back
    return date(n // 12, n % 12 + 1, 1)


def _cat(db: Session, book: str, name: str, owner: int | None) -> int | None:
    q = select(Category.id).where(Category.book == book, Category.name == name)
    if book == "personal":
        q = q.where(Category.owner_id == owner)
    return db.scalar(q)


class _Book:
    """Collects transactions for one account and keeps its running balance."""

    def __init__(self, db: Session, acct: Account, opening: Decimal):
        self.db, self.acct, self.balance = db, acct, opening
        self.rows: list[Transaction] = []

    def add(self, day: date, amount: float | Decimal, desc: str, payee: str, cat: int | None, **kw) -> Transaction:
        amt = D(str(round(float(amount), 2)))
        t = Transaction(account_id=self.acct.id, posted=day, amount=amt, description=desc, payee=payee, category_id=cat,
                        source="simplefin", reviewed=True, cat_source="rule", **kw)
        self.rows.append(t)
        return t


def create(db: Session, months: int = 7, seed: int = 7, today: date | None = None, password: str = DEMO_PASSWORD) -> dict:
    """Fill an empty database with the demo household. Returns the two users' ids."""
    if db.scalar(select(User.id).limit(1)) is not None:
        raise RuntimeError("The demo data only goes into an empty database")
    rnd = random.Random(seed)
    today = today or date.today()
    alex = User(username="alex", display_name="Alex", password_hash=security.hash_password(password), is_admin=True,
                house_access=True, house_slot="a", active=True)
    sam = User(username="sam", display_name="Sam", password_hash=security.hash_password(password), is_admin=False,
               house_access=True, house_slot="b", active=True)
    db.add_all([alex, sam])
    db.flush()
    seed_categories(db)
    seed_personal(db, alex.id)
    seed_personal(db, sam.id)
    db.flush()
    house.refresh_people(db)

    A = lambda **kw: Account(**{"currency": "USD", "is_manual": False, "hidden": False, "balance": D(0), **kw})  # noqa: E731
    checking = A(name="Everyday Checking ••1029", institution="Maple Credit Union", type="checking", book="personal",
                 owner_id=alex.id, simplefin_id="demo-chk")
    savings = A(name="High-Yield Savings ••5521", institution="Harbor Bank", type="savings", book="personal", owner_id=alex.id,
                simplefin_id="demo-sav")
    card = A(name="Rewards Card ••4417", institution="Summit Card", type="credit", book="personal", owner_id=alex.id,
             simplefin_id="demo-card", interest_rate=D("22.90"), monthly_payment=D("45"))
    loan = A(name="Student Loan", institution="Lakeside Loan Servicing", type="loan", book="personal", owner_id=alex.id,
             simplefin_id="demo-loan", interest_rate=D("5.50"), original_principal=D("28000"), monthly_payment=D("310"),
             loan_kind="student")
    roth = A(name="Roth IRA", institution="Evergreen Investments", type="investment", book="personal", owner_id=alex.id,
             is_manual=True, tax_type="roth_ira")
    joint = A(name="Joint Checking ••7310", institution="Maple Credit Union", type="checking", book="house", owner_id=alex.id,
              simplefin_id="demo-joint")
    sams = A(name="Sam's Checking ••8802", institution="Harbor Bank", type="checking", book="personal", owner_id=sam.id,
             simplefin_id="demo-sam")
    db.add_all([checking, savings, card, loan, roth, joint, sams])
    db.flush()

    pc = lambda n: _cat(db, "personal", n, alex.id)  # noqa: E731
    ps = lambda n: _cat(db, "personal", n, sam.id)  # noqa: E731
    hc = lambda n: _cat(db, "house", n, None)  # noqa: E731
    chk, sav, crd, jnt, smb = (_Book(db, checking, D("2850")), _Book(db, savings, D("8200")), _Book(db, card, D("-640")),
                               _Book(db, joint, D("1900")), _Book(db, sams, D("1700")))
    loan_bal, roth_bal = D("-24800"), D("9400")
    snaps: list[BalanceSnapshot] = []

    first = _month_start(today, months - 1)
    for mi in range(months):
        m0 = _month_start(first, -mi)
        last_day = (_month_start(m0, -1) - timedelta(days=1)).day
        days = [m0 + timedelta(days=i) for i in range(last_day) if m0 + timedelta(days=i) <= today]
        if not days:
            break
        on = lambda d: m0.replace(day=min(d, last_day))  # noqa: E731
        live = lambda d: on(d) <= today  # noqa: E731
        # income: every other Friday + a part-time check mid-month
        for d in days:
            if d.weekday() == 4 and (d - date(2024, 1, 5)).days % 14 == 0:
                chk.add(d, 1785, "ACME HEALTH PAYROLL DIR DEP", "Acme Health", pc("Paycheck"))
                smb.add(d, 1490, "NORTHWIND PAYROLL", "Northwind", ps("Paycheck"))
        if live(15):
            chk.add(on(15), 620 + rnd.randint(-40, 60), "BLUE DOOR CAFE PAYROLL", "Blue Door Cafe", pc("Side income"))
        # the shared household: both put money in, rent and bills come out
        if live(1):
            chk.add(on(1), -1150, "TRANSFER TO JOINT CHECKING", "Transfer to Joint Checking", pc("Housing (to House)"))
            jnt.add(on(1), 1150, "TRANSFER FROM ALEX", "Alex", hc("Contributions"), contributor="a")
            smb.add(on(2), -1150, "TRANSFER TO JOINT", "Transfer to Joint", ps("Housing (to House)"))
            jnt.add(on(2), 1150, "TRANSFER FROM SAM", "Sam", hc("Contributions"), contributor="b")
            jnt.add(on(1), -1900, "RIVERSIDE APARTMENTS RENT", "Riverside Apartments", hc("Rent"))
        if live(9):
            jnt.add(on(9), -round(rnd.uniform(70, 145), 2), "CITY ELECTRIC CO", "City Electric", hc("Electric"))
        if live(12):
            jnt.add(on(12), -70, "FASTLINK INTERNET", "Fastlink Internet", hc("Internet"))
        if live(20) and m0.month % 3 == 0:
            jnt.add(on(20), -round(rnd.uniform(90, 130), 2), "TOWN WATER DEPT", "Town Water", hc("Water"))
        for dom in (4, 11, 18, 25):
            if live(dom):
                jnt.add(on(dom), -round(rnd.uniform(55, 140), 2), "FRESH MARKET #212", "Fresh Market", hc("Food"))
        if live(14):
            jnt.add(on(14), -round(rnd.uniform(28, 46), 2), "PET PANTRY", "Pet Pantry", hc("Pet food"))
            jnt.add(on(22), -round(rnd.uniform(15, 40), 2), "HOMEGOODS DEPOT", "Homegoods Depot", hc("House supplies")) if live(22) else None
        # everyday spending on the card
        for d in days:
            r = rnd.random()
            if d.weekday() == 5:
                crd.add(d, -round(rnd.uniform(45, 120), 2), "GREENLEAF GROCERY 0412", "Greenleaf Grocery", pc("Groceries"))
            if r < 0.22:
                place = rnd.choice([("CORNER COFFEE CO", "Corner Coffee"), ("BURRITO BARN 118", "Burrito Barn"),
                                    ("NOODLE HOUSE", "Noodle House"), ("SLICE PIZZA", "Slice Pizza")])
                crd.add(d, -round(rnd.uniform(5, 42), 2), place[0], place[1], pc("Dining"))
            elif r < 0.32:
                crd.add(d, -round(rnd.uniform(32, 58), 2), "QUICKFUEL 2231", "QuickFuel", pc("Gas & auto"))
            elif r < 0.37:
                crd.add(d, -round(rnd.uniform(18, 95), 2), rnd.choice(["MEGAMART #55", "ONLINE MARKETPLACE"]),
                        rnd.choice(["MegaMart", "Online Marketplace"]), pc("Shopping"))
        if live(3):
            crd.add(on(3), -15.49, "STREAMFLIX", "Streamflix", pc("Subscriptions"))
        if live(8):
            crd.add(on(8), -11.99, "TUNEBOX MUSIC", "Tunebox", pc("Subscriptions"))
        if live(19):
            crd.add(on(19), -96, "SAFEDRIVE AUTO INSURANCE", "SafeDrive Insurance", pc("Insurance"))
        if mi == months - 3 and live(17):
            crd.add(on(17), -1199, "TECHWORLD LAPTOP", "TechWorld", pc("Shopping"))
        if mi % 2 == 1 and live(26):
            crd.add(on(26), -round(rnd.uniform(14, 29), 2), "INTEREST CHARGE ON PURCHASES", "Interest charge", pc("Fees"))
        # paying the card, the loan, saving and investing
        if live(21):
            pay = D(str(round(min(float(-crd.balance) * 0.9 + 200, 1800), 2))) if crd.balance < 0 else D("200")
            chk.add(on(21), -pay, "SUMMIT CARD PAYMENT", "Summit Card payment", pc("Transfers"))
            crd.add(on(22), pay, "PAYMENT THANK YOU", "Payment - thank you", pc("Transfers"))
        if live(16):
            chk.add(on(16), -310, "LAKESIDE LOAN SVC PMT", "Lakeside Loan Servicing", pc("Loan payments"))
            loan_bal += D("310") - (abs(loan_bal) * D("0.055") / 12).quantize(D("0.01"))
        if live(5):
            chk.add(on(5), -300, "TRANSFER TO SAVINGS", "Transfer to savings", pc("Transfers"))
            sav.add(on(5), 300, "TRANSFER FROM CHECKING", "Transfer from checking", pc("Transfers"))
        if live(28):
            sav.add(on(28), round(float(sav.balance) * 0.04 / 12, 2), "INTEREST PAID", "Interest", pc("Other income"))
            chk.add(on(28), -200, "EVERGREEN INVESTMENTS ROTH", "Evergreen Investments", pc("Investing"))
            roth_bal += D("200") + (roth_bal * D(str(rnd.uniform(-0.02, 0.025)))).quantize(D("0.01"))
            db.add(InvestmentFlow(account_id=roth.id, date=on(28), amount=D("200"), note="monthly contribution"))
        # Sam's everyday spending
        for d in days:
            if rnd.random() < 0.45:
                smb.add(d, -round(rnd.uniform(8, 75), 2), rnd.choice(["CORNER COFFEE CO", "GREENLEAF GROCERY 0412", "QUICKFUEL 2231"]),
                        "Everyday", ps("Other"))
        # month-end balances
        for b in (chk, sav, crd, jnt, smb):
            b.balance = b.balance + sum((t.amount for t in b.rows if t.posted.month == m0.month and t.posted.year == m0.year), D(0))
            snaps.append(BalanceSnapshot(account_id=b.acct.id, date=min(on(last_day), today), balance=b.balance))
        snaps.append(BalanceSnapshot(account_id=loan.id, date=min(on(last_day), today), balance=loan_bal))
        snaps.append(BalanceSnapshot(account_id=roth.id, date=min(on(last_day), today), balance=roth_bal))

    week_ago = today - timedelta(days=6)
    for b in (chk, sav, crd, jnt, smb):
        for t in b.rows:
            t.reviewed = t.posted < week_ago
            if t.posted > today - timedelta(days=2) and b is crd:
                t.pending = True
        db.add_all(b.rows)
        b.acct.balance, b.acct.balance_date = b.balance, today
    loan.balance, loan.balance_date = loan_bal, today
    roth.balance, roth.balance_date = roth_bal, today
    roth.asset_class, roth.asset_mix = "mix", '{"stocks": 90, "bonds": 10}'
    from .holdings import save as save_holdings  # what the brokerage reports; Growth & returns splits by these
    db.flush()
    save_holdings(db, roth, [
        {"symbol": sym, "name": name, "asset_class": cls, "quantity": None, "value": (roth_bal * D(share)).quantize(D("0.01")),
         "cost_basis": (roth_bal * D(share) * D(cost)).quantize(D("0.01"))}
        for sym, name, cls, share, cost in (("VTI", "Vanguard Total Stock Market ETF", "stocks", "0.6", "0.82"),
                                            ("VXUS", "Vanguard Total International Stock ETF", "stocks", "0.28", "0.9"),
                                            ("BND", "Vanguard Total Bond Market ETF", "bonds", "0.09", "1.04"),
                                            ("VMFXX", "Vanguard Federal Money Market Fund", "cash", "0.03", "1"))], today)
    db.add_all(snaps)
    _investment_history(db, A, alex, roth, first, rnd)

    for name, amount in (("Groceries", 420), ("Dining", 160), ("Gas & auto", 150), ("Subscriptions", 30), ("Shopping", 180)):
        db.add(Budget(book="personal", owner_id=alex.id, category_id=pc(name), amount=D(amount), warn_pct=80))
    db.add(Budget(book="house", owner_id=None, category_id=hc("Food"), amount=D(450), warn_pct=80))
    db.add(Goal(name="Emergency fund", owner_id=alex.id, target=D("12000"), account_id=savings.id, saved=D(0),
                target_date=_month_start(today, -10)))
    db.add(SetAside(book="personal", owner_id=alex.id, name="Car insurance renewal", yearly=D("1150"), due_month=((today.month + 4) % 12) or 12,
                    category_id=pc("Insurance"), started=first, saved_at_start=D("300")))
    for n, q, low, unit in (("Paper towels", 2, 2, "rolls"), ("Dish soap", 1, 1, "bottles"), ("Coffee beans", 1, 1, "bags"),
                            ("Pet litter", 3, 1, "boxes")):
        db.add(Item(name=n, quantity=D(q), low_at=D(low), unit=unit, category="Household"))
    db.add(Chore(name="Replace the furnace filter", every_n=3, every_unit="months", next_due=today + timedelta(days=12)))
    db.add(Chore(name="Clean the dryer vent", every_n=6, every_unit="months", next_due=today - timedelta(days=3)))
    db.commit()
    return {"alex": alex.id, "sam": sam.id}


def _investment_history(db: Session, A, alex: User, roth: Account, first: date, rnd: random.Random) -> None:
    """Years of made-up investment history, so Growth & returns has something to show over 3, 5 and 10 years:
    the Roth IRA's earlier years (as if typed in from old statements), a taxable brokerage and a crypto wallet."""
    today = date.today()
    # Roth IRA: yearly values and contributions back to 2017, leading up to where the monthly history starts
    years = list(range(today.year - 9, first.year))
    bal = D("0")
    path = []
    for y in years:
        put = D("5500") if y < 2019 else D("6000")
        bal = (bal + put) * D(str(1 + rnd.uniform(-0.08, 0.2)))
        path.append((date(y, 12, 31), bal.quantize(D("0.01")), put))
    if path:  # scale so the last typed year meets the start of the monthly history
        start = db.scalar(select(BalanceSnapshot.balance).where(BalanceSnapshot.account_id == roth.id)
                          .order_by(BalanceSnapshot.date).limit(1)) or D("9400")
        k = start / path[-1][1]
        for d, b, put in path:
            db.add(BalanceSnapshot(account_id=roth.id, date=d, balance=(b * k).quantize(D("0.01"))))
            db.add(InvestmentFlow(account_id=roth.id, date=d, amount=(put * k).quantize(D("0.01")), note="from old statements"))
    # a taxable brokerage, 80/20 stocks and bonds, monthly since 6 years ago
    brokerage = A(name="Brokerage", institution="Evergreen Investments", type="investment", book="personal",
                  owner_id=alex.id, is_manual=True, tax_type="brokerage", asset_class="mix",
                  asset_mix='{"stocks": 80, "bonds": 20}')
    crypto = A(name="Crypto wallet", institution="Coin Exchange", type="investment", book="personal", owner_id=alex.id,
               is_manual=True, asset_class="crypto")
    db.add_all([brokerage, crypto])
    db.flush()
    for acct, months, monthly, lo, hi in ((brokerage, 72, D("250"), -0.04, 0.05), (crypto, 36, D("50"), -0.22, 0.25)):
        bal = D("0")
        for i in range(months, -1, -1):
            m_end = _month_start(today, i - 1) - timedelta(days=1) if i else today
            bal = (bal * D(str(1 + rnd.uniform(lo, hi)))).quantize(D("0.01")) + monthly
            db.add(InvestmentFlow(account_id=acct.id, date=m_end, amount=monthly, note="monthly contribution"))
            db.add(BalanceSnapshot(account_id=acct.id, date=m_end, balance=bal))
        acct.balance, acct.balance_date = bal, today
