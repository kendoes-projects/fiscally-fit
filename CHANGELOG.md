# Changelog

## Unreleased

- **Growth & returns** (Investments page): money put in vs. what it's worth and how much is growth, for this month, this
  year, 1/3/5/10 years, everything or your own dates; by kind of investment (stocks, bonds, crypto, cash…, with mixed
  accounts split by percentage) and by kind of account; a money-weighted return % and per-year %; year by year; and a
  way to type in or import past years from old statements.
- Settings search, a welcome tour, CSV budget plans (with a template, or start by hand), Undo in Review.
- Fixes: dates on Windows, backups no longer report success when the dump failed, `BIND` setting.

## 1.0.0: first public release

Everything listed in the README, plus the groundwork for running it as an open-source project:

- Routes split into one module per feature; shared helpers in one place.
- Database migrations with Alembic; installs from before migrations are brought up to date automatically.
- One scheduler module with a run log (Settings → Background jobs, admin only).
- A pytest suite on made-up demo data, run on SQLite and PostgreSQL; ruff and mypy.
- Demo mode and a first-run checklist; no personal defaults.
- Front-end pages load on demand; large pages split into parts.
- Docker Compose setup with PostgreSQL and nightly backups; Unraid templates; images on GitHub Container Registry.
