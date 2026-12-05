"""Database migrations: a new database is built by them, an install from before them is brought up to date without
touching its data, and the models never drift from the migrations."""
import json
import os
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Column, Integer, MetaData, Table, create_engine, inspect, text

from app import db as dbmod
from app.db import Base

HERE = Path(__file__).resolve().parent.parent
sqlite_only = pytest.mark.skipif(not os.environ["DATABASE_URL"].startswith("sqlite"), reason="uses throwaway SQLite files")


def _diff(url):
    e = create_engine(url)
    with e.connect() as c:
        d = compare_metadata(MigrationContext.configure(c, opts={"compare_type": False}), Base.metadata)
    e.dispose()
    return [x for x in d if not (isinstance(x, tuple) and x[0] in ("add_index", "remove_index"))]


def test_models_match_migrations(ids):
    """If this fails, a model changed without a migration: cd backend && alembic revision --autogenerate -m '…'"""
    assert _diff(os.environ["DATABASE_URL"]) == []


@sqlite_only
def test_old_install_is_brought_up_to_date(tmp_path, ids):
    url = f"sqlite:///{tmp_path / 'old.db'}"
    base = json.loads((HERE / "migrations" / "baseline_schema.json").read_text())
    # an "old" database: only some baseline tables, one of them missing a column, plus a row of data
    eng = create_engine(url)
    md = MetaData()
    for t in Base.metadata.sorted_tables:
        if t.name in ("users", "settings", "accounts"):
            cols = [c._copy() for c in t.columns if c.name in base[t.name] and c.name != "tax_type"]
            Table(t.name, md, *cols)
    md.create_all(eng)
    with eng.begin() as c:
        c.execute(text("insert into users (username, password_hash) values ('old', 'x')"))
    eng.dispose()
    saved = dbmod.engine
    try:
        dbmod.init_engine(url)
        dbmod.init_engine(url)  # a second start changes nothing
    finally:
        dbmod.engine = saved
        dbmod.SessionLocal.configure(bind=saved)
    e = create_engine(url)
    with e.connect() as c:
        assert c.execute(text("select version_num from alembic_version")).scalar() == _head()
        assert c.execute(text("select username from users")).scalar() == "old"
    assert "tax_type" in {c["name"] for c in inspect(e).get_columns("accounts")}
    e.dispose()
    assert _diff(url) == []


def _head():
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    cfg = Config(str(HERE / "alembic.ini"))
    cfg.set_main_option("script_location", str(HERE / "migrations"))
    return ScriptDirectory.from_config(cfg).get_current_head()


def test_unused_imports_dont_hide_models():
    assert {"job_runs", "login_events", "plaid_items", "receipts"} <= set(Base.metadata.tables)
    _ = Column, Integer
