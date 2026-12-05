"""Alembic environment: uses the app's models and DATABASE_URL (or the connection the app hands over)."""
from alembic import context
from sqlalchemy import create_engine, pool

from app import config, models  # noqa: F401  (registers every table)
from app.db import Base
from app.fieldcrypt import EncryptedBytes, EncryptedText

target_metadata = Base.metadata


def render_item(type_, obj, autogen_context):
    """Encrypted columns are stored as plain binary / text; write them that way in migration files."""
    if type_ == "type" and isinstance(obj, EncryptedBytes):
        return "sa.LargeBinary()"
    if type_ == "type" and isinstance(obj, EncryptedText):
        return "sa.Text()"
    return False


def run() -> None:
    conn = context.config.attributes.get("connection")
    opts = dict(target_metadata=target_metadata, render_item=render_item, compare_type=False,
                render_as_batch=True)  # batch mode so column changes also work on SQLite
    if conn is not None:
        context.configure(connection=conn, **opts)
        with context.begin_transaction():
            context.run_migrations()
        return
    eng = create_engine(config.DATABASE_URL, poolclass=pool.NullPool)
    with eng.connect() as c:
        context.configure(connection=c, **opts)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    context.configure(url=config.DATABASE_URL, target_metadata=target_metadata, render_item=render_item, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()
else:
    run()
