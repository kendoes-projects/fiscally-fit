# Changelog

## 1.0.0 — first public release

Everything listed in the README, plus the groundwork for running it as an open-source project:

- Routes split into one module per feature; shared helpers in one place.
- Database migrations with Alembic; installs from before migrations are brought up to date automatically.
- One scheduler module with a run log (Settings → Background jobs, admin only).
- A pytest suite on made-up demo data, run on SQLite and PostgreSQL; ruff and mypy.
- Demo mode and a first-run checklist; no personal defaults.
- Front-end pages load on demand; large pages split into parts.
- Docker Compose setup with PostgreSQL and nightly backups; Unraid templates; images on GitHub Container Registry.
