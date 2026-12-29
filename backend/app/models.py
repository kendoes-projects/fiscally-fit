from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base
from .fieldcrypt import EncryptedBytes, EncryptedText

Money = Numeric(14, 2)

BOOKS = ("personal", "house")
ACCOUNT_TYPES = ("checking", "savings", "credit", "loan", "investment", "other")
CATEGORY_KINDS = ("expense", "income", "transfer", "contribution")
SPLITS = ("shared", "a", "b", "custom")  # shared = 50/50, a/b = one person only



BANK_SOURCES = ("simplefin", "plaid")  # rows that came straight from a bank connection

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str | None] = mapped_column(String(80))
    is_admin: Mapped[bool | None] = mapped_column(Boolean, default=False)
    house_access: Mapped[bool | None] = mapped_column(Boolean, default=False)
    house_slot: Mapped[str | None] = mapped_column(String(1))  # "a" / "b": one of the two people splitting bills
    active: Mapped[bool | None] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime | None] = mapped_column(DateTime, server_default=func.now())
    totp_secret: Mapped[str | None] = mapped_column(String(255))  # encrypted; set = two-step login is on
    totp_backup: Mapped[str | None] = mapped_column(Text)  # hashed one-time backup codes (JSON)
    session_epoch: Mapped[int | None] = mapped_column(Integer, default=0)  # bump = every session signed out

    @property
    def name(self) -> str:
        return self.display_name or self.username


class JobRun(Base):
    """One run of a scheduled job (bank sync, reminders…), for Settings → Background jobs. Kept 30 days."""
    __tablename__ = "job_runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    job: Mapped[str] = mapped_column(String(40), index=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    seconds: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    ok: Mapped[bool] = mapped_column(Boolean, default=True)
    summary: Mapped[str | None] = mapped_column(Text)
    error: Mapped[str | None] = mapped_column(Text)


class LoginEvent(Base):
    """One sign-in attempt, for the login history in Settings."""
    __tablename__ = "login_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(Integer, index=True)
    username: Mapped[str | None] = mapped_column(String(80))
    at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)
    ok: Mapped[bool] = mapped_column(Boolean, default=False)
    method: Mapped[str | None] = mapped_column(String(20))  # password / 2fa / backup code / invite / pin
    device: Mapped[str | None] = mapped_column(String(80))
    device_id: Mapped[str | None] = mapped_column(String(20))
    ip: Mapped[str | None] = mapped_column(String(64))
    note: Mapped[str | None] = mapped_column(String(200))


class Invite(Base):
    """A one-time link: join as a new user, or reset an existing user's password."""
    __tablename__ = "invites"
    id: Mapped[int] = mapped_column(primary_key=True)
    token: Mapped[str] = mapped_column(String(64), unique=True)
    kind: Mapped[str] = mapped_column(String(10), default="join")  # join / reset
    user_id: Mapped[int | None] = mapped_column(Integer)  # for reset
    note: Mapped[str | None] = mapped_column(String(80))
    house_access: Mapped[bool] = mapped_column(Boolean, default=False)
    house_slot: Mapped[str | None] = mapped_column(String(1))
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    used_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime | None] = mapped_column(DateTime, server_default=func.now())


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[str | None] = mapped_column(Text)


class Account(Base):
    __tablename__ = "accounts"
    id: Mapped[int] = mapped_column(primary_key=True)
    simplefin_id: Mapped[str | None] = mapped_column(String(255), unique=True)
    institution: Mapped[str | None] = mapped_column(String(255))
    name: Mapped[str] = mapped_column(String(255))
    display_name: Mapped[str | None] = mapped_column(String(255))
    book: Mapped[str | None] = mapped_column(String(20))  # None = not assigned yet
    owner_id: Mapped[int | None] = mapped_column(Integer, index=True)  # who connected/added it
    type: Mapped[str] = mapped_column(String(20), default="checking")
    currency: Mapped[str] = mapped_column(String(10), default="USD")
    balance: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))
    available_balance: Mapped[Decimal | None] = mapped_column(Money)
    balance_date: Mapped[date | None] = mapped_column(Date)
    is_manual: Mapped[bool] = mapped_column(Boolean, default=False)
    loan_kind: Mapped[str | None] = mapped_column(String(10))  # loans tab it belongs to: student (default) / auto
    # tax treatment of an investment/savings account: roth_ira, trad_ira, 401k, roth_401k, hsa, 529, brokerage
    tax_type: Mapped[str | None] = mapped_column(String(12))
    # what the money is invested in, for Growth & returns: stocks / bonds / crypto / cash / real_estate / other / mix,
    # and for "mix" the split as JSON, e.g. {"stocks": 70, "bonds": 30}
    asset_class: Mapped[str | None] = mapped_column(String(12))
    asset_mix: Mapped[str | None] = mapped_column(Text)
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    interest_rate: Mapped[Decimal | None] = mapped_column(Numeric(7, 3))
    original_principal: Mapped[Decimal | None] = mapped_column(Money)
    monthly_payment: Mapped[Decimal | None] = mapped_column(Money)
    # Student loans: words that identify this servicer's payments in your bank account (comma-separated).
    payment_match: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    @property
    def label(self) -> str:
        return self.display_name or self.name


class InvestmentFlow(Base):
    """Money you put into (positive) or took out of (negative) an investment account, typed in or imported for
    the years before its transactions were in the app. Growth & returns adds these to the transactions it finds."""
    __tablename__ = "investment_flows"
    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    date: Mapped[date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Money)
    note: Mapped[str | None] = mapped_column(String(80))


class CellLock(Base):
    """A House spreadsheet cell set to "use my own amount": bank charges for that bill and month stop counting
    (they're still listed in the cell), and the typed amount is the cell's value."""
    __tablename__ = "cell_locks"
    __table_args__ = (UniqueConstraint("month", "category_id", "slot", name="uq_cell_lock"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    month: Mapped[date] = mapped_column(Date)  # first of the month
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id", ondelete="CASCADE"))
    slot: Mapped[str] = mapped_column(String(10))  # bills: shared / a / b; money put in: the contributor


class Holding(Base):
    """One position in an investment account, as of the last bank sync (Plaid or SimpleFIN). Replaced on every sync;
    the account's value history stays in BalanceSnapshot."""
    __tablename__ = "holdings"
    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    symbol: Mapped[str | None] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(200))
    asset_class: Mapped[str] = mapped_column(String(12))  # a growth.ASSET_CLASSES key, or "unset"
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(20, 6))
    value: Mapped[Decimal] = mapped_column(Money)
    cost_basis: Mapped[Decimal | None] = mapped_column(Money)
    as_of: Mapped[date] = mapped_column(Date)


class BalanceSnapshot(Base):
    __tablename__ = "balance_snapshots"
    __table_args__ = (UniqueConstraint("account_id", "date"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    date: Mapped[date] = mapped_column(Date)
    balance: Mapped[Decimal] = mapped_column(Money)


class Category(Base):
    __tablename__ = "categories"
    __table_args__ = (UniqueConstraint("book", "owner_id", "name", name="uq_category_book_owner_name"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    book: Mapped[str] = mapped_column(String(20))
    owner_id: Mapped[int | None] = mapped_column(Integer, index=True)  # personal categories belong to one user
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(20), default="expense")
    color: Mapped[str] = mapped_column(String(9), default="#8E8E93")
    group_name: Mapped[str | None] = mapped_column(String(40))  # Housing, Food, … (used by the cash-flow diagram)
    # bills paid early in the month are usually last month's: payments on the 1st..early_days count for the month before
    early_days: Mapped[int | None] = mapped_column(Integer)


class Transaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (UniqueConstraint("account_id", "simplefin_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    simplefin_id: Mapped[str | None] = mapped_column(String(255))
    posted: Mapped[date] = mapped_column(Date, index=True)
    amount: Mapped[Decimal] = mapped_column(Money)  # negative = money out
    description: Mapped[str] = mapped_column(Text, default="")
    payee: Mapped[str] = mapped_column(String(255), default="")
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"))
    category_manual: Mapped[bool] = mapped_column(Boolean, default=False)
    pending: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str | None] = mapped_column(EncryptedText)
    split: Mapped[str] = mapped_column(String(10), default="shared")
    split_a_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    contributor: Mapped[str | None] = mapped_column(String(1))  # "a" / "b" for House deposits
    source: Mapped[str] = mapped_column(String(20), default="simplefin")
    # Set when the user marks this transaction as a copy of another one; it is then left out everywhere.
    asset_id: Mapped[int | None] = mapped_column(Integer, index=True)  # a cost of owning this asset (repairs, parts)
    parent_id: Mapped[int | None] = mapped_column(Integer, index=True)  # a part of a split charge
    has_parts: Mapped[bool | None] = mapped_column(Boolean, default=False)  # split into parts: the parts count, not this
    for_month: Mapped[date | None] = mapped_column(Date)  # the month this payment is for, when it isn't the month it posted
    duplicate_of: Mapped[int | None] = mapped_column(Integer)
    # Set on a Personal transaction that was moved to the House side: points at its House copy. The original stays
    # (hidden, like a duplicate) so a bank sync recognises it and doesn't bring it back.
    moved_to: Mapped[int | None] = mapped_column(Integer, index=True)
    # True when the app is waiting for a receipt photo for this purchase.
    receipt_wanted: Mapped[bool | None] = mapped_column(Boolean)
    # Review inbox: False = waiting for review; None (older rows) counts as reviewed.
    reviewed: Mapped[bool | None] = mapped_column(Boolean)
    cat_source: Mapped[str | None] = mapped_column(String(10))  # rule | history | ai | manual
    cat_confidence: Mapped[float | None] = mapped_column(Numeric(4, 2))

    account: Mapped[Account] = relationship(lazy="joined")
    category: Mapped[Category | None] = relationship(lazy="joined")


class Rule(Base):
    __tablename__ = "rules"
    id: Mapped[int] = mapped_column(primary_key=True)
    book: Mapped[str] = mapped_column(String(20))
    owner_id: Mapped[int | None] = mapped_column(Integer, index=True)
    match: Mapped[str] = mapped_column(String(10), default="contains")  # contains/starts/regex
    pattern: Mapped[str] = mapped_column(String(255))
    account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    min_amount: Mapped[Decimal | None] = mapped_column(Money)
    max_amount: Mapped[Decimal | None] = mapped_column(Money)
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="CASCADE"))
    split: Mapped[str | None] = mapped_column(String(10))
    contributor: Mapped[str | None] = mapped_column(String(1))
    priority: Mapped[int] = mapped_column(Integer, default=0)
    # personal rules can also move matching transactions to the House side
    move_house: Mapped[bool | None] = mapped_column(Boolean, default=False)
    house_account_id: Mapped[int | None] = mapped_column(Integer)
    house_category_id: Mapped[int | None] = mapped_column(Integer)


class DuplicateDecision(Base):
    """A pair the user reviewed and said are both real ("keep both")."""
    __tablename__ = "duplicate_decisions"
    __table_args__ = (UniqueConstraint("tx_a", "tx_b"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    tx_a: Mapped[int] = mapped_column(Integer)
    tx_b: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


# ---------- household: upkeep reminders and supplies ----------

class Item(Base):
    """Something kept in the house (bleach, cat litter, eggs) with a count."""
    __tablename__ = "items"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(40), default="Household")
    quantity: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("0"))
    unit: Mapped[str | None] = mapped_column(String(30))
    low_at: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))  # put on the shopping list at or below this
    on_list: Mapped[bool] = mapped_column(Boolean, default=False)   # added to the shopping list by hand
    notes: Mapped[str | None] = mapped_column(Text)
    photo: Mapped[bytes | None] = mapped_column(EncryptedBytes, deferred=True)
    photo_type: Mapped[str | None] = mapped_column(String(40))
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())


class Chore(Base):
    """A recurring upkeep task (change the HVAC filter every 3 months)."""
    __tablename__ = "chores"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    notes: Mapped[str | None] = mapped_column(Text)
    every_n: Mapped[int] = mapped_column(Integer, default=1)
    every_unit: Mapped[str] = mapped_column(String(10), default="months")  # days / weeks / months
    last_done: Mapped[date | None] = mapped_column(Date)
    next_due: Mapped[date] = mapped_column(Date)
    item_id: Mapped[int | None] = mapped_column(ForeignKey("items.id", ondelete="SET NULL"))  # uses one of these when done
    # Optional mileage schedule (car upkeep): due every N miles on a vehicle from the home info vault.
    vehicle_id: Mapped[int | None] = mapped_column(Integer)
    every_miles: Mapped[int | None] = mapped_column(Integer)
    last_miles: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class ChoreLog(Base):
    __tablename__ = "chore_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    chore_id: Mapped[int] = mapped_column(ForeignKey("chores.id", ondelete="CASCADE"), index=True)
    done_on: Mapped[date] = mapped_column(Date)


# ---------- assistant features ----------

class Notification(Base):
    """In-app inbox; also remembers what was already sent to the phone so nothing repeats."""
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(160), unique=True)
    owner_id: Mapped[int | None] = mapped_column(Integer, index=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    link: Mapped[str | None] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(30), default="info")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    read: Mapped[bool] = mapped_column(Boolean, default=False)
    pushed: Mapped[bool] = mapped_column(Boolean, default=False)


class RecurringOverride(Base):
    """User's label for a detected recurring charge (bill / subscription / not recurring)."""
    __tablename__ = "recurring_overrides"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(200), unique=True)
    owner_id: Mapped[int | None] = mapped_column(Integer, index=True)
    label: Mapped[str | None] = mapped_column(String(20))  # bill / subscription / ignore
    name: Mapped[str | None] = mapped_column(String(120))


class SetAside(Base):
    """A yearly cost saved up for a little each month (gifts, travel, car insurance, registration...)."""
    __tablename__ = "set_asides"
    id: Mapped[int] = mapped_column(primary_key=True)
    book: Mapped[str] = mapped_column(String(20), default="personal")
    owner_id: Mapped[int | None] = mapped_column(Integer, index=True)
    name: Mapped[str] = mapped_column(String(120))
    yearly: Mapped[Decimal] = mapped_column(Money)
    due_month: Mapped[int | None] = mapped_column(Integer)  # month it's usually spent (1-12); None = through the year
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="SET NULL"))
    account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"))  # a savings account it lives in
    started: Mapped[date] = mapped_column(Date)
    saved_at_start: Mapped[Decimal] = mapped_column(Money, default=0)
    first_due: Mapped[date | None] = mapped_column(Date)  # save toward this due date first (e.g. skip one that's too close)


class Bill(Base):
    """A bill typed in by hand (e.g. rent paid by check) for the upcoming-bills calendar."""
    __tablename__ = "bills"
    id: Mapped[int] = mapped_column(primary_key=True)
    book: Mapped[str] = mapped_column(String(20), default="house")
    owner_id: Mapped[int | None] = mapped_column(Integer, index=True)
    name: Mapped[str] = mapped_column(String(120))
    amount: Mapped[Decimal] = mapped_column(Money)
    day_of_month: Mapped[int] = mapped_column(Integer, default=1)
    every_months: Mapped[int] = mapped_column(Integer, default=1)
    start_month: Mapped[date | None] = mapped_column(Date)
    is_subscription: Mapped[bool] = mapped_column(Boolean, default=False)


class VaultEntry(Base):
    """Home info: appliances, warranties, documents, lease, insurance, vehicles."""
    __tablename__ = "vault_entries"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(30), default="Appliance")
    name: Mapped[str] = mapped_column(String(160))
    brand: Mapped[str | None] = mapped_column(String(120))
    model: Mapped[str | None] = mapped_column(String(120))
    serial: Mapped[str | None] = mapped_column(String(120))
    purchased_on: Mapped[date | None] = mapped_column(Date)
    expires_on: Mapped[date | None] = mapped_column(Date)  # warranty end, lease end, policy renewal
    remind_days: Mapped[int | None] = mapped_column(Integer)
    odometer: Mapped[int | None] = mapped_column(Integer)
    odometer_date: Mapped[date | None] = mapped_column(Date)
    notes: Mapped[str | None] = mapped_column(EncryptedText)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class VaultFile(Base):
    __tablename__ = "vault_files"
    id: Mapped[int] = mapped_column(primary_key=True)
    entry_id: Mapped[int] = mapped_column(ForeignKey("vault_entries.id", ondelete="CASCADE"), index=True)
    filename: Mapped[str] = mapped_column(String(200))
    content_type: Mapped[str] = mapped_column(String(80))
    size: Mapped[int] = mapped_column(Integer)
    data: Mapped[bytes] = mapped_column(EncryptedBytes, deferred=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Goal(Base):
    __tablename__ = "goals"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120))
    owner_id: Mapped[int | None] = mapped_column(Integer, index=True)
    target: Mapped[Decimal] = mapped_column(Money)
    target_date: Mapped[date | None] = mapped_column(Date)
    account_id: Mapped[int | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"))
    saved: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))  # used when no account is linked
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Receipt(Base):
    __tablename__ = "receipts"
    id: Mapped[int] = mapped_column(primary_key=True)
    image: Mapped[bytes] = mapped_column(EncryptedBytes, deferred=True)
    content_type: Mapped[str] = mapped_column(String(40))
    owner_id: Mapped[int | None] = mapped_column(Integer, index=True)
    status: Mapped[str] = mapped_column(String(20), default="waiting")  # waiting / done / failed / reviewed
    transaction_id: Mapped[int | None] = mapped_column(ForeignKey("transactions.id", ondelete="SET NULL"))
    merchant: Mapped[str | None] = mapped_column(String(160))
    receipt_date: Mapped[date | None] = mapped_column(Date)
    total: Mapped[Decimal | None] = mapped_column(Money)
    items_json: Mapped[str | None] = mapped_column(EncryptedText)
    error: Mapped[str | None] = mapped_column(Text)
    note: Mapped[str | None] = mapped_column(EncryptedText)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    processed_at: Mapped[datetime | None] = mapped_column(DateTime)
    link_manual: Mapped[bool | None] = mapped_column(Boolean, default=False)  # you linked/unlinked it yourself: leave it alone


class ShareLink(Base):
    __tablename__ = "share_links"
    id: Mapped[int] = mapped_column(primary_key=True)
    token: Mapped[str] = mapped_column(String(64), unique=True)
    label: Mapped[str] = mapped_column(String(80), default="Shared link")
    can_edit: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Budget(Base):
    """A monthly spending limit for one category (or all spending when category_id is empty)."""
    __tablename__ = "budgets"
    id: Mapped[int] = mapped_column(primary_key=True)
    book: Mapped[str] = mapped_column(String(20), default="personal")
    owner_id: Mapped[int | None] = mapped_column(Integer, index=True)  # personal budgets belong to one person
    category_id: Mapped[int | None] = mapped_column(ForeignKey("categories.id", ondelete="CASCADE"))
    amount: Mapped[Decimal] = mapped_column(Money)
    warn_pct: Mapped[int] = mapped_column(Integer, default=80)
    created_at: Mapped[datetime | None] = mapped_column(DateTime, server_default=func.now())


class BudgetLimit(Base):
    """What a budget's limit was in one month. `moved` is money shifted in (+) or out (-) for that month only."""
    __tablename__ = "budget_limits"
    __table_args__ = (UniqueConstraint("budget_id", "month"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    budget_id: Mapped[int] = mapped_column(ForeignKey("budgets.id", ondelete="CASCADE"), index=True)
    month: Mapped[date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Money)
    moved: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))


class PlaidItem(Base):
    """One bank login connected through Plaid (a Plaid "Item"). The access token is encrypted with APP_SECRET."""
    __tablename__ = "plaid_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int | None] = mapped_column(Integer, index=True)
    item_id: Mapped[str] = mapped_column(String(120), unique=True)
    access_token: Mapped[str] = mapped_column(Text)  # encrypted
    institution_id: Mapped[str | None] = mapped_column(String(60))
    institution: Mapped[str | None] = mapped_column(String(200))
    cursor: Mapped[str | None] = mapped_column(Text)  # /transactions/sync position
    status: Mapped[str] = mapped_column(String(20), default="ok")  # ok / needs_login / error / removed
    error: Mapped[str | None] = mapped_column(Text)
    last_sync: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Asset(Base):
    """Something you own and keep track of the money side of: what it cost, what it costs to keep, what it's worth."""
    __tablename__ = "assets"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int | None] = mapped_column(Integer, index=True)
    name: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(30), default="Electronics")
    purchased_on: Mapped[date | None] = mapped_column(Date)
    price: Mapped[Decimal | None] = mapped_column(Money)
    transaction_id: Mapped[int | None] = mapped_column(Integer)  # the purchase
    life_years: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))  # how long it should last
    resale_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 1))  # % of price it's worth at the end of its life
    value_now: Mapped[Decimal | None] = mapped_column(Money)  # your own estimate, beats the straight-line one
    warranty_until: Mapped[date | None] = mapped_column(Date)
    sold_on: Mapped[date | None] = mapped_column(Date)
    sold_for: Mapped[Decimal | None] = mapped_column(Money)
    vault_id: Mapped[int | None] = mapped_column(Integer)  # Home info entry with the manuals / receipts
    notes: Mapped[str | None] = mapped_column(EncryptedText)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Loan(Base):
    """One loan (or loan group) at a servicer. The figures are a snapshot from a statement on `as_of`;
    today's numbers come from adding the payments made since and the interest accrued since."""
    __tablename__ = "loans"
    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    loan_type: Mapped[str | None] = mapped_column(String(60))
    status: Mapped[str | None] = mapped_column(String(40))
    rate: Mapped[Decimal] = mapped_column(Numeric(7, 3))  # yearly %, e.g. 4.530
    principal: Mapped[Decimal] = mapped_column(Money)
    interest: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))  # unpaid interest through as_of
    as_of: Mapped[date] = mapped_column(Date)  # interest is counted through the end of this day
    payment: Mapped[Decimal] = mapped_column(Money, default=Decimal("0"))  # regular monthly payment
    next_due: Mapped[date | None] = mapped_column(Date)
    position: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class LoanPayment(Base):
    __tablename__ = "loan_payments"
    id: Mapped[int] = mapped_column(primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    transaction_id: Mapped[int | None] = mapped_column(ForeignKey("transactions.id", ondelete="SET NULL"), unique=True)
    date: Mapped[date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(Money)
    source: Mapped[str] = mapped_column(String(10), default="manual")  # bank / manual
    note: Mapped[str | None] = mapped_column(String(160))
    ignored: Mapped[bool] = mapped_column(Boolean, default=False)  # a bank match that isn't really a loan payment
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
