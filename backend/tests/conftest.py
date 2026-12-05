"""Test setup: every test session gets a fresh database (SQLite by default, Postgres if TEST_DATABASE_URL is set),
built by the migrations and filled with the made-up demo household (app/demo.py)."""
import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
_tmp = tempfile.mkdtemp(prefix="ff-tests-")
os.environ.setdefault("APP_SECRET", "test-secret-not-for-real-use")
os.environ.setdefault("STATIC_DIR", str(Path(_tmp) / "static"))
os.environ["SYNC_ENABLED"] = "false"
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_tmp}/test.db"

from fastapi.testclient import TestClient  # noqa: E402

from app import db as dbmod  # noqa: E402
from app import demo  # noqa: E402
from app.main import create_app  # noqa: E402

PASSWORD = demo.DEMO_PASSWORD


def _fresh_database():
    url = os.environ["DATABASE_URL"]
    if url.startswith("sqlite"):
        p = Path(url.split("///", 1)[1])
        if p.exists():
            p.unlink()
    else:  # Postgres: start from an empty schema
        from sqlalchemy import create_engine, text
        eng = create_engine(url)
        with eng.begin() as c:
            c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public"))
        eng.dispose()
    dbmod.engine = None
    dbmod.init_engine(url)
    s = dbmod.SessionLocal()
    ids = demo.create(s)
    s.close()
    return ids


@pytest.fixture(scope="session")
def ids():
    return _fresh_database()


@pytest.fixture(scope="session")
def app(ids):
    return create_app()


def _client(app, username: str) -> TestClient:
    c = TestClient(app)
    c.__enter__()
    r = c.post("/api/auth/login", json={"username": username, "password": PASSWORD})
    assert r.status_code == 200, r.text
    return c


@pytest.fixture(scope="session")
def client(app):
    """Signed in as Alex (admin, House slot a)."""
    c = _client(app, "alex")
    yield c
    c.__exit__(None, None, None)


@pytest.fixture(scope="session")
def client_sam(app, client):
    """Signed in as Sam (House slot b, not admin)."""
    return _client(app, "sam")


@pytest.fixture
def db(ids):
    s = dbmod.SessionLocal()
    yield s
    s.close()


@pytest.fixture
def as_alex(ids):
    from app.access import acting_as
    from app.models import User
    s = dbmod.SessionLocal()
    with acting_as(s.get(User, ids["alex"])):
        yield s
    s.close()
