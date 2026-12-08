"""Category names from other apps must map without crashing, including ones that have synonyms but no match."""
from sqlalchemy import select

from app import csv_import
from app.models import Category

ROCKET = ["Dining & Drinks", "Credit Card Payment", "Shopping", "Investment", "Auto & Transport", "Internal Transfers",
          "Entertainment & Rec.", "Income", "Bills & Utilities", "Groceries", "Fees", "Cash & Checks", "Home & Garden",
          "Savings Transfer", "Loan Payment", "Education", "Software & Tech", "Health & Wellness", "Personal Care",
          "Medical", "Travel & Vacation", "Computer build ", "Taxes", "Subscriptions", "Dining", "Interest charges",
          "Apple Card installments", "Fees & government", "Tolls"]


def test_every_rocket_money_category_maps(db, as_alex):
    for only in ([], list(db.scalars(select(Category)))):  # with no categories yet, and with the demo set
        for name in ROCKET:
            got = csv_import.map_category(name, only)
            assert got == "skip" or got == "auto" or got.startswith(("cat:", "new:")), (name, got)


def test_preview_of_a_multi_account_file(client):
    text = ("Date,Account,Payee,Description,Amount,Category,Notes\n"
            "2026-11-28,Chase credit card ••2867,CHARLIE CHAN,CHARLIE CHAN,-18.86,Dining & Drinks,\n"
            "2026-11-27,Discover Checking account ••0344,PAYROLL,PAYROLL,1500.00,Income,\n")
    r = client.post("/api/csv/preview", json={"text": text, "filename": "rm.csv"})
    assert r.status_code == 200, r.text
    assert {c["name"] for c in r.json()["file_categories"]} == {"Dining & Drinks", "Income"}
