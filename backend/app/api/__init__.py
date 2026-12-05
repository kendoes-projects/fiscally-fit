"""All of Fiscally Fit's API routes, one module per feature. `include_all(app)` wires them in."""
from fastapi import FastAPI

from . import (
    accounts,
    ai,
    anomalies,
    assets,
    auth,
    bills,
    budgets,
    car,
    cashflow,
    categories,
    category_edit,
    debt,
    duplicates,
    full_review,
    goals,
    house,
    household,
    imports,
    loans,
    notify,
    people,
    plaid,
    receipts,
    review,
    rules,
    scenarios,
    set_asides,
    shares,
    simplefin,
    splits,
    stats,
    system,
    timeline,
    transactions,
    vault,
    wealth,
)

# Order matters only where two routes could match the same URL; this keeps the original order.
MODULES = [system, auth, simplefin, ai, plaid, accounts, categories, transactions, duplicates, full_review, car, cashflow,
           set_asides, imports, household, rules, stats, house,
           category_edit, notify, bills, vault, budgets, wealth, timeline, assets, splits, scenarios, debt, anomalies, goals,
           receipts, shares, people, review]


def include_all(app: FastAPI) -> None:
    for m in MODULES:
        app.include_router(m.router)
    for r in loans.routers:
        app.include_router(r)
