from sqlalchemy import select
from sqlalchemy.orm import Session

from .access import owner
from .models import Category, User

PERSONAL = [
    ("Paycheck", "income", "#30D158"),
    ("Side income", "income", "#00DAC3"),
    ("Other income", "income", "#3CD3FE"),
    ("Groceries", "expense", "#6D7CFF"),
    ("Dining", "expense", "#DB34F2"),
    ("Gas & auto", "expense", "#FF9230"),
    ("Car payment", "expense", "#0091FF"),
    ("Insurance", "expense", "#B78A66"),
    ("Housing (to House)", "expense", "#00D2E0"),
    ("Shopping", "expense", "#FF375F"),
    ("Subscriptions", "expense", "#FFD600"),
    ("Entertainment", "expense", "#FF4245"),
    ("Health", "expense", "#30D158"),
    ("Personal care", "expense", "#DB34F2"),
    ("Education", "expense", "#6D7CFF"),
    ("Gifts", "expense", "#FF9230"),
    ("Travel", "expense", "#3CD3FE"),
    ("Loan payments", "expense", "#B78A66"),
    ("Fees", "expense", "#FF4245"),
    ("Other", "expense", "#8E8E93"),
    ("Investing", "transfer", "#9BA0AA"),
    ("Transfers", "transfer", "#9BA0AA"),
]

HOUSE = [
    ("Rent", "expense", "#30D158"),
    ("Water", "expense", "#3CD3FE"),
    ("Electric", "expense", "#FFD600"),
    ("Gas (utility)", "expense", "#FF9230"),
    ("Internet", "expense", "#0091FF"),
    ("Phone", "expense", "#FF375F"),
    ("Food", "expense", "#6D7CFF"),
    ("Pet food", "expense", "#B78A66"),
    ("Pet supplies", "expense", "#DB34F2"),
    ("House supplies", "expense", "#00DAC3"),
    ("Renter's insurance", "expense", "#9BA0AA"),
    ("Deposit", "expense", "#00D2E0"),
    ("Moving & one-time", "expense", "#FF4245"),
    ("Other", "expense", "#8E8E93"),
    ("Contributions", "contribution", "#30D158"),
    ("Transfers", "transfer", "#9BA0AA"),
]


GROUPS = ["Income", "Housing", "Food", "Transport", "Bills & Utilities", "Shopping", "Health", "Fun", "Financial", "Other"]
DEFAULT_GROUP = {
    "Housing (to House)": "Housing", "Rent": "Housing", "Deposit": "Housing", "Moving & one-time": "Housing",
    "Renter's insurance": "Housing", "House supplies": "Housing",
    "Groceries": "Food", "Dining": "Food", "Food": "Food", "Cat food": "Food", "Pet food": "Food",
    "Gas & auto": "Transport", "Car payment": "Transport", "Travel": "Fun",
    "Insurance": "Financial", "Loan payments": "Financial", "Fees": "Financial",
    "Subscriptions": "Bills & Utilities", "Water": "Bills & Utilities", "Electric": "Bills & Utilities",
    "Gas (utility)": "Bills & Utilities", "Internet": "Bills & Utilities", "Phone": "Bills & Utilities",
    "Shopping": "Shopping", "Gifts": "Shopping", "Cat supplies": "Shopping", "Pet supplies": "Shopping",
    "Health": "Health", "Personal care": "Health",
    "Entertainment": "Fun", "Education": "Other", "Other": "Other",
}


def default_group(name: str, kind: str) -> str | None:
    if kind in ("income", "contribution"):
        return "Income"
    if kind == "transfer":
        return None
    return DEFAULT_GROUP.get(name, "Other")


def fill_groups(db: Session) -> None:
    """Give every category without a group a sensible one (runs at startup)."""
    for c in db.scalars(select(Category).where(Category.group_name.is_(None))):
        g = default_group(c.name, c.kind)
        if g:
            c.group_name = g
    db.commit()


def seed_categories(db: Session) -> None:
    """Shared House categories once, and the starter Personal categories for anyone who has none."""
    house = {c.name for c in db.scalars(select(Category).where(Category.book == "house"))}
    for name, kind, color in HOUSE:
        # a brand-new install gets the whole starter set; an existing one only the categories the app relies on
        if name not in house and (not house or kind == "contribution" or name == "Other"):
            db.add(Category(book="house", name=name, kind=kind, color=color, group_name=default_group(name, kind)))
    db.commit()
    for u in db.scalars(select(User)):
        seed_personal(db, u.id)


def seed_personal(db: Session, uid: int) -> None:
    have = {c.name for c in db.scalars(select(Category).where(Category.book == "personal", Category.owner_id == uid))}
    if have:
        return
    for name, kind, color in PERSONAL:
        db.add(Category(book="personal", owner_id=uid, name=name, kind=kind, color=color, group_name=default_group(name, kind)))
    db.commit()


def category_by_name(db: Session, book: str, name: str) -> Category | None:
    q = select(Category).where(Category.book == book, Category.name == name)
    if book == "personal":
        q = q.where(Category.owner_id == owner())
    return db.scalar(q)
