"""API routes for the Loans tabs: /api/student-loans and /api/auto-loans (same features, separate loans and plan)."""
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from .. import loans
from ..access import ensure_account
from ..db import get_db
from ..models import Account, Loan, LoanPayment
from .deps import current_user

MAX_PDF = 10 * 1024 * 1024


class LoanBody(BaseModel):
    servicer: str | None = None
    account_id: int | None = None
    name: str
    loan_type: str | None = None
    status: str | None = None
    rate: float
    principal: float
    interest: float = 0
    as_of: date
    payment: float = 0
    next_due: date | None = None


class StatementBody(BaseModel):
    servicer: str = ""
    loans: list[dict]


class PaymentBody(BaseModel):
    account_id: int
    date: date
    amount: float
    note: str | None = None


class PaymentPatch(BaseModel):
    ignored: bool | None = None


class AccountPatch(BaseModel):
    match: str | None = None
    name: str | None = None




class LinkBody(BaseModel):
    account_id: int


def make_router(kind: str, prefix: str) -> APIRouter:
    app = APIRouter()
    async def set_kind():  # async so the setting carries into the request's worker thread
        tok = loans.KIND.set(kind)
        try:
            yield
        finally:
            loans.KIND.reset(tok)

    auth = Depends(current_user)
    scoped = Depends(set_kind)
    default_servicer = "Car loan" if kind == "auto" else "Student loans"

    def own_loan(db: Session, lid: int) -> Loan:
        ln = db.get(Loan, lid)
        if ln is None:
            raise HTTPException(404, "Not found")
        ensure_account(db.get(Account, ln.account_id))
        return ln

    def own_account(db: Session, aid: int) -> Account:
        a = db.get(Account, aid)
        if a is None:
            raise HTTPException(404, "Not found")
        return ensure_account(a)

    @app.get(prefix)
    def get_loans(db: Session = Depends(get_db), _=auth, __=scoped):
        loans.detect_payments(db)
        loans.refresh(db)
        return loans.overview(db)

    @app.post(prefix + "/import")
    async def import_statement(file: UploadFile | None = File(None), text: str | None = Form(None), _=auth, __=scoped):
        """Read a statement and return what was found. Nothing is saved until /api/loans/statement."""
        if file is not None:
            data = await file.read()
            if len(data) > MAX_PDF:
                raise HTTPException(400, "That file is too big (10 MB max)")
            try:
                text = loans.pdf_text(data) if data[:5] == b"%PDF-" else data.decode("utf-8", "ignore")
            except Exception:
                raise HTTPException(400, "Couldn't read that PDF")
        if not text:
            raise HTTPException(400, "Upload the PDF or paste the page text")
        found = loans.parse_nelnet(text)
        if not found["loans"]:
            raise HTTPException(400, "No loans found. Save Nelnet's My Loans page (with every group expanded) as a PDF and try again.")
        return found

    @app.post(prefix + "/statement")
    def save_statement(body: StatementBody, db: Session = Depends(get_db), _=auth, __=scoped):
        if not body.loans:
            raise HTTPException(400, "No loans to save")
        for d in body.loans:
            if not d.get("name") or d.get("rate") is None or d.get("principal") is None or not d.get("as_of"):
                raise HTTPException(400, "Each loan needs a name, rate, principal and statement date")
        acct = loans.ensure_account(db, (body.servicer or default_servicer).strip()[:60] or default_servicer)
        loans.save_statement(db, acct, body.loans)
        loans.detect_payments(db)
        loans.refresh(db)
        return loans.overview(db)

    @app.post(prefix + "/loan")
    def add_loan(body: LoanBody, db: Session = Depends(get_db), _=auth, __=scoped):
        acct = loans.link_account(db, own_account(db, body.account_id)) if body.account_id else loans.ensure_account(db, body.servicer or default_servicer)
        n = len(loans._loans(db, [acct.id]))
        db.add(Loan(account_id=acct.id, name=body.name.strip()[:60], loan_type=body.loan_type, status=body.status,
                    rate=Decimal(str(body.rate)), principal=Decimal(str(body.principal)), interest=Decimal(str(body.interest)),
                    as_of=body.as_of, payment=Decimal(str(body.payment)), next_due=body.next_due, position=n))
        db.commit()
        loans.detect_payments(db)
        loans.refresh(db)
        return loans.overview(db)

    @app.put(prefix + "/loan/{lid}")
    def update_loan(lid: int, body: LoanBody, db: Session = Depends(get_db), _=auth, __=scoped):
        ln = own_loan(db, lid)
        ln.name, ln.loan_type, ln.status = body.name.strip()[:60], body.loan_type, body.status
        ln.rate, ln.principal, ln.interest = Decimal(str(body.rate)), Decimal(str(body.principal)), Decimal(str(body.interest))
        ln.as_of, ln.payment, ln.next_due = body.as_of, Decimal(str(body.payment)), body.next_due
        db.commit()
        loans.detect_payments(db)
        loans.refresh(db)
        return loans.overview(db)

    @app.delete(prefix + "/loan/{lid}")
    def delete_loan(lid: int, db: Session = Depends(get_db), _=auth, __=scoped):
        ln = own_loan(db, lid)
        acct_id = ln.account_id
        db.delete(ln)
        db.commit()
        if not loans._loans(db, [acct_id]):
            a = db.get(Account, acct_id)
            if not a.simplefin_id:
                a.balance = Decimal("0")
            db.commit()
        loans.detect_payments(db)
        loans.refresh(db)
        return loans.overview(db)

    @app.post(prefix + "/payments")
    def add_payment(body: PaymentBody, db: Session = Depends(get_db), _=auth, __=scoped):
        own_account(db, body.account_id)
        if body.amount <= 0:
            raise HTTPException(400, "Enter the amount you paid")
        db.add(LoanPayment(account_id=body.account_id, date=body.date, amount=Decimal(str(round(body.amount, 2))),
                           source="manual", note=(body.note or "")[:160] or None))
        db.commit()
        loans.detect_payments(db)
        loans.refresh(db)
        return loans.overview(db)

    @app.patch(prefix + "/payments/{pid}")
    def patch_payment(pid: int, body: PaymentPatch, db: Session = Depends(get_db), _=auth, __=scoped):
        p = db.get(LoanPayment, pid)
        if p is None:
            raise HTTPException(404, "Not found")
        own_account(db, p.account_id)
        if body.ignored is not None:
            p.ignored = body.ignored
        db.commit()
        loans.detect_payments(db)
        loans.refresh(db)
        return loans.overview(db)

    @app.delete(prefix + "/payments/{pid}")
    def delete_payment(pid: int, db: Session = Depends(get_db), _=auth, __=scoped):
        p = db.get(LoanPayment, pid)
        if p is None:
            raise HTTPException(404, "Not found")
        own_account(db, p.account_id)
        if p.source == "bank":
            p.ignored = True  # keep it so it isn't found again
        else:
            db.delete(p)
        db.commit()
        loans.detect_payments(db)
        loans.refresh(db)
        return loans.overview(db)

    @app.put(prefix + "/accounts/{aid}")
    def patch_account(aid: int, body: AccountPatch, db: Session = Depends(get_db), _=auth, __=scoped):
        a = own_account(db, aid)
        if body.match is not None:
            a.payment_match = body.match.strip()[:120]
        if body.name:
            a.display_name = body.name.strip()[:120]
        db.commit()
        loans.detect_payments(db)
        loans.refresh(db)
        return loans.overview(db)

    @app.get(prefix + "/plan")
    def get_plan(db: Session = Depends(get_db), _=auth, __=scoped):
        return loans.plan_result(db)

    @app.post(prefix + "/plan")
    def set_plan(body: dict, db: Session = Depends(get_db), _=auth, __=scoped):
        plan = loans.save_plan(db, body)
        return loans.plan_result(db, plan)
    return app


routers = [make_router("student", "/api/student-loans"), make_router("auto", "/api/auto-loans")]
