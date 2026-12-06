"""API routes for the house-assistant features."""
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import access, budget_plans, budgets
from ..access import owner
from ..db import get_db
from ..models import Budget, Category
from .deps import _404, auth, check_book, current_user

router = APIRouter()

class BudgetBody(BaseModel):
    book: str = "personal"
    category_id: int | None = None
    amount: Decimal | None = None
    warn_pct: int | None = None
    all_spending: bool = False


def my_budget(db: Session, bid: int) -> Budget:
    b = db.get(Budget, bid)
    if not b or b not in budgets.visible(db):
        _404()
    return b

@router.get("/api/budgets/house-share")
def get_house_share(db: Session = Depends(get_db), _=Depends(current_user)):
    return budgets.house_share_info(db)

@router.post("/api/budgets/house-share")
def set_house_share(body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    return budgets.save_house_share(db, body)

@router.get("/api/budgets/moves")
def budget_moves(book: str = "personal", db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(book)
    return {"moves": budgets.moves_this_month(db), "suggested": budgets.suggest_moves(db, book)}

@router.post("/api/budgets/move")
def budget_move(body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    try:
        return budgets.move(db, body.get("from_id"), body.get("to_id"), body.get("amount") or 0, note=str(body.get("note") or ""))
    except (ValueError, TypeError, ArithmeticError) as exc:
        db.rollback()
        raise HTTPException(400, str(exc) or "Couldn't move that")

@router.delete("/api/budgets/move/{mid}")
def budget_move_undo(mid: int, db: Session = Depends(get_db), _=Depends(current_user)):
    try:
        return budgets.undo_move(db, mid)
    except ValueError as exc:
        raise HTTPException(404, str(exc))

@router.get("/api/safe-to-spend")
def safe_to_spend(account_id: int | None = None, horizon: str | None = None, db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import safe_spend
    return safe_spend.compute(db, account_id, horizon)

@router.put("/api/safe-to-spend/prefs")
def safe_to_spend_prefs(body: dict, db: Session = Depends(get_db), _=Depends(current_user)):
    from .. import safe_spend
    return safe_spend.save_prefs(db, body)

@router.get("/api/budgets/history")
def budgets_history(book: str = "personal", months: int = 12, db: Session = Depends(get_db), _=Depends(current_user)):
    check_book(book)
    from .. import budgets
    return budgets.history(db, book, max(2, min(months, 36)))

@router.get("/api/budgets")
def list_budgets(book: str, db: Session = Depends(get_db), _=auth):
    check_book(book)
    return [budgets.status(db, b) for b in budgets.visible(db, book)]

@router.post("/api/budgets")
def create_budget(body: BudgetBody, db: Session = Depends(get_db), _=auth):
    check_book(body.book)
    if body.amount is None or body.amount <= 0:
        raise HTTPException(400, "Set a monthly amount")
    if body.category_id is not None and not access.can_see_category(db.get(Category, body.category_id)):
        raise HTTPException(400, "Unknown category")
    if body.category_id is None and not body.all_spending:
        raise HTTPException(400, "Pick a category, or All spending")
    b = Budget(book=body.book, owner_id=owner() if body.book == "personal" else None, category_id=body.category_id,
               amount=body.amount, warn_pct=max(10, min(99, body.warn_pct or 80)))
    db.add(b)
    db.flush()
    budgets.save_limit(db, b, date.today().replace(day=1))
    db.commit()
    return budgets.status(db, b)

@router.patch("/api/budgets/{bid}")
def patch_budget(bid: int, body: BudgetBody, db: Session = Depends(get_db), _=auth):
    b = my_budget(db, bid)
    if body.amount is not None and body.amount > 0 and Decimal(str(body.amount)) != Decimal(b.amount):
        old = Decimal(b.amount)
        b.amount = body.amount
        db.flush()
        budgets.changed_amount(db, b, old)
    if body.warn_pct is not None:
        b.warn_pct = max(10, min(99, body.warn_pct))
    db.commit()
    return budgets.status(db, b)

@router.delete("/api/budgets/{bid}")
def delete_budget(bid: int, db: Session = Depends(get_db), _=auth):
    db.delete(my_budget(db, bid))
    db.commit()
    return {"ok": True}

# ----- budget plans (Edward Jones PDFs → budgets that switch on each stage's start month) -----
@router.get("/api/budget-plan")
def get_budget_plan(db: Session = Depends(get_db), _=auth):
    return budget_plans.summary(db)

@router.post("/api/budget-plan/read")
async def read_budget_plan(files: list[UploadFile] = File(...), db: Session = Depends(get_db), _=auth):
    from .. import loans as _loans
    out = []
    for f in files[:6]:
        data = await f.read()
        if len(data) > 15 * 1024 * 1024:
            raise HTTPException(400, f"{f.filename} is too big")
        try:
            stages = budget_plans.read_file(data, f.filename or "", _loans.pdf_text)
        except Exception:
            raise HTTPException(400, f"Couldn't read {f.filename}")
        if not stages:
            raise HTTPException(400, f"No budget lines found in {f.filename}. Use a CSV with a 'line' column and a "
                                     "'monthly' column (download the template), or an Edward Jones budget PDF.")
        out += [{**p, "lines": budget_plans.default_mapping(db, p["lines"])} for p in stages]
    return {"stages": sorted(out, key=lambda x: x["starts"] or ""), "categories": budget_plans.summary(db)["categories"]}

@router.get("/api/budget-plan/template.csv")
def budget_plan_template(_=auth):
    from fastapi.responses import Response
    return Response(budget_plans.CSV_TEMPLATE, media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="budget-plan-template.csv"'})

@router.get("/api/budget-plan/blank")
def blank_budget_plan(db: Session = Depends(get_db), _=auth):
    """Start a plan by hand: one line per spending category, all at $0."""
    cats = budget_plans.summary(db)["categories"]
    lines = [{"label": c["name"], "amount": 0, "map": f"cat:{c['id']}"} for c in cats]
    return {"stages": [{"name": "My plan", "starts": None, "lines": lines, "income": 0, "source": "by hand"}],
            "categories": cats}

@router.put("/api/budget-plan")
def save_budget_plan(body: dict, db: Session = Depends(get_db), _=auth):
    try:
        budget_plans.save_plan(db, body.get("stages") or [])
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    return budget_plans.summary(db)

@router.delete("/api/budget-plan")
def clear_budget_plan(db: Session = Depends(get_db), _=auth):
    budget_plans.clear(db)
    return budget_plans.summary(db)

# ----- goals & debt payoff -----
