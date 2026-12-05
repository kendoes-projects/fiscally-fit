import logging
import time

from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from . import config

log = logging.getLogger("finance")


class Base(DeclarativeBase):
    pass


engine = None
SessionLocal = sessionmaker(expire_on_commit=False)


def init_engine(url: str | None = None):
    global engine
    url = url or config.DATABASE_URL
    kwargs: dict = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    engine = create_engine(url, **kwargs)
    SessionLocal.configure(bind=engine)
    from . import models  # noqa: F401  (register tables)

    # The database may still be starting (e.g. right after a server reboot): wait up to ~60 s.
    for attempt in range(30):
        try:
            migrate(engine)
            break
        except OperationalError:
            if attempt == 29:
                raise
            log.warning("Database not reachable yet, retrying in 2 s…")
            time.sleep(2)
    return engine


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def migrate(eng) -> None:
    """Bring the database schema up to date with Alembic (backend/migrations).

    * New, empty database: every migration runs from the start.
    * Database from before migrations existed (any Fiscally Fit / Fiscally Fit install older than the first public release):
      it is brought up to the baseline the old way (create missing tables, add missing columns) and then marked as
      being at the baseline, so later migrations apply normally. Nothing in your data changes.
    * Otherwise: any new migrations run."""
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import inspect

    here = __import__("pathlib").Path(__file__).resolve().parent.parent
    cfg = Config(str(here / "alembic.ini"))
    cfg.set_main_option("script_location", str(here / "migrations"))
    tables = set(inspect(eng).get_table_names())
    legacy = "alembic_version" not in tables and bool(tables & set(Base.metadata.tables))
    if legacy:
        from .upgrade import drop_old_constraints
        drop_old_constraints(eng)
    with eng.begin() as conn:
        cfg.attributes["connection"] = conn
        if legacy:
            _legacy_to_baseline(conn, here / "migrations" / "baseline_schema.json")
            command.stamp(cfg, "0001")
            log.info("Existing database marked as migration 0001 (baseline)")
        command.upgrade(cfg, "head")


def _legacy_to_baseline(conn, schema_file) -> None:
    """Bring a pre-migration database to exactly the baseline (0001) schema: create baseline tables it lacks and add
    baseline columns it lacks. Tables and columns added by later migrations are left to those migrations."""
    import json

    from sqlalchemy import MetaData, Table, inspect, text

    base = json.loads(schema_file.read_text())
    have_tables = set(inspect(conn).get_table_names())
    md = MetaData()
    for t in Base.metadata.sorted_tables:
        if t.name not in base:
            continue
        if t.name not in have_tables and set(t.columns.keys()) <= set(base[t.name]):
            t.create(conn)  # unchanged since the baseline: create it exactly as the models say
        Table(t.name, md, *[c._copy() for c in t.columns if c.name in base[t.name]])
    md.create_all(conn, checkfirst=True)  # tables changed since the baseline: only their baseline columns
    insp = inspect(conn)
    for t in md.sorted_tables:
        have = {c["name"] for c in insp.get_columns(t.name)}
        for col in t.columns:
            if col.name not in have:
                conn.execute(text(f"ALTER TABLE {t.name} ADD COLUMN {col.name} {col.type.compile(dialect=conn.dialect)}"))
                log.info("Added column %s.%s", t.name, col.name)
