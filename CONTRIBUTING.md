# Contributing

Thanks for helping! Bug reports, fixes and ideas are all welcome — open an issue first for anything big.

## Layout

```
backend/
  app/
    main.py          app factory: middleware, routers, the built front end
    api/             one module per feature (accounts, budgets, plaid, …); shared helpers in deps.py,
                     serializers.py and schemas.py
    *.py             the logic each feature uses (budgets.py, transfers.py, plaid_sync.py, …)
    models.py        database tables (SQLAlchemy 2)
    scheduler.py     everything that runs on a timer, with a run log
    startup.py       things done once at start-up
    fieldcrypt.py    encryption for private fields;  signin.py  sessions, PIN lock, headers
    privacy.py       the privacy filter in front of AI requests
    demo.py          the made-up demo household (demo mode, tests, screenshots)
  migrations/        Alembic migrations (run automatically at start-up)
  tests/             pytest suite, on the demo data
frontend/src/
  App.tsx            shell, navigation, routes (pages load on demand)
  pages/             one file per page; big pages have a folder of parts (settings/, loans/, sheet/)
  components/        shared pieces
```

## Before you open a pull request

```bash
cd backend && ruff check . && mypy app && pytest
cd frontend && npm run build
```

- **Changed a model?** Add a migration: `alembic revision --autogenerate -m "what changed"`, read it, commit it.
  `tests/test_migrations.py` fails if models and migrations drift apart.
- **New feature?** Add a test that uses the demo data (`client`, `client_sam`, `as_alex` fixtures in
  `tests/conftest.py`). Never commit real financial data or personal details — the demo generator is the place for
  examples.
- **Typing:** new modules must pass mypy. Older modules are listed under `[[tool.mypy.overrides]]` in
  `backend/pyproject.toml`; taking one off the list (by fixing its errors) is a very welcome contribution.
- Keep the wording in the app plain and friendly; amounts are always real money, so be careful with anything that
  could count a dollar twice.

By contributing you agree that your contributions are licensed under the AGPL-3.0.
