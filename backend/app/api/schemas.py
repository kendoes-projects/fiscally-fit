from decimal import Decimal

from pydantic import BaseModel


class Credentials(BaseModel):
    username: str
    password: str
    code: str | None = None


class TokenBody(BaseModel):
    token: str


class AccountPatch(BaseModel):
    book: str | None = None
    type: str | None = None
    display_name: str | None = None
    hidden: bool | None = None
    interest_rate: Decimal | None = None
    original_principal: Decimal | None = None
    monthly_payment: Decimal | None = None
    tax_type: str | None = None
    clear_book: bool = False


class ManualAccount(BaseModel):
    name: str
    book: str = "personal"
    type: str = "investment"
    balance: Decimal = Decimal(0)
    interest_rate: Decimal | None = None
    original_principal: Decimal | None = None
    monthly_payment: Decimal | None = None


class BalanceEntry(BaseModel):
    balance: Decimal
    date: str | None = None


class CategoryBody(BaseModel):
    book: str
    name: str
    kind: str = "expense"
    color: str = "#8E8E93"


class TxPatch(BaseModel):
    category_id: int | None = None
    clear_category: bool = False
    notes: str | None = None
    split: str | None = None
    split_a_pct: Decimal | None = None
    contributor: str | None = None
    clear_contributor: bool = False
    for_month: str | None = None  # "YYYY-MM": the month this payment is for; "" = the month it posted


class ManualTx(BaseModel):
    account_id: int
    posted: str
    amount: Decimal
    description: str
    category_id: int | None = None
    split: str = "shared"
    contributor: str | None = None


class DupBody(BaseModel):
    hide_id: int | None = None
    keep_id: int | None = None
    a: int | None = None
    b: int | None = None


class AISettingsBody(BaseModel):
    url: str | None = None
    model: str | None = None
    enabled: bool | None = None


class AskBody(BaseModel):
    book: str
    question: str
    use: str | None = None  # "local" / "cloud": override the default for this one question


class ReviewBody(BaseModel):
    book: str
    year: int
    month: int
    use: str | None = None


class CloudAIBody(BaseModel):
    provider: str | None = None
    base_url: str | None = None
    model: str | None = None
    api_key: str | None = None  # leave out to keep the saved key; "" removes it
    routes: dict | None = None


class ChoreBody(BaseModel):
    name: str | None = None
    notes: str | None = None
    every_n: int | None = None
    every_unit: str | None = None
    next_due: str | None = None
    last_done: str | None = None
    item_id: int | None = None
    clear_item: bool = False
    vehicle_id: int | None = None
    every_miles: int | None = None
    last_miles: int | None = None
    clear_vehicle: bool = False


class DoneBody(BaseModel):
    date: str | None = None


class ItemBody(BaseModel):
    name: str | None = None
    category: str | None = None
    quantity: Decimal | None = None
    unit: str | None = None
    low_at: Decimal | None = None
    clear_low_at: bool = False
    on_list: bool | None = None
    notes: str | None = None


class AdjustBody(BaseModel):
    delta: Decimal


class CellBody(BaseModel):
    year: int
    month: int
    category_id: int
    split: str = "shared"
    contributor: str | None = None
    amount: Decimal | None = None
    locked: bool = False


class RuleBody(BaseModel):
    book: str
    pattern: str
    match: str = "contains"
    account_id: int | None = None
    min_amount: Decimal | None = None
    max_amount: Decimal | None = None
    category_id: int | None = None
    split: str | None = None
    contributor: str | None = None
    priority: int = 0
    apply_existing: bool = True


# ---------- routes ----------
