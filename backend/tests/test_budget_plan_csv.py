from app import budget_plans


def test_template_reads_as_two_stages():
    stages = budget_plans.parse_csv(budget_plans.CSV_TEMPLATE, "template.csv")
    assert [(s["name"], s["starts"]) for s in stages] == [("Pay off the car", "2026-06"), ("After the car", "2027-03")]
    first = stages[0]
    assert {"label": "Groceries", "amount": 450.0} in first["lines"]
    assert first["income"] == 4200.0


def test_simple_two_column_file_named_by_month():
    text = "Category;Amount\nRent;$1,500.00\nGroceries;400\n\nTotal;\n"
    [st] = budget_plans.parse_csv(text, "Budget June 2026.csv")
    assert st["starts"] == "2026-06" and st["name"] == "Budget June 2026"
    assert st["lines"] == [{"label": "Rent", "amount": 1500.0}, {"label": "Groceries", "amount": 400.0}]


def test_no_header_and_excel_bom():
    [st] = budget_plans.parse_csv("﻿Dining,120\nGas,80\n", "plan.csv")
    assert [ln["label"] for ln in st["lines"]] == ["Dining", "Gas"] and st["starts"] is None


def test_api_reads_csv_and_offers_template(client):
    r = client.get("/api/budget-plan/template.csv")
    assert r.status_code == 200 and r.text.startswith("plan,starts,line,monthly")
    r = client.post("/api/budget-plan/read", files=[("files", ("plan.csv", b"line,monthly\nGroceries,300\n", "text/csv"))])
    assert r.status_code == 200
    line = r.json()["stages"][0]["lines"][0]
    assert line["label"] == "Groceries" and line["map"].startswith("cat:")
    assert client.get("/api/budget-plan/blank").json()["stages"][0]["lines"]
