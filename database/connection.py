"""Database connections: one that can write (imports and edits) and one that can only read (analysis)."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import Engine, create_engine, event, inspect, text
from sqlalchemy.engine import make_url

from database.models import Base, Customer, Product

# Columns that databases made by an older version do not have yet.
NEW_COLUMNS = (Customer.__table__.c.customer_name, Product.__table__.c.sale_price)


def _add_new_columns(engine: Engine) -> None:
    """Update an older database without losing its data."""
    inspector = inspect(engine)
    for column in NEW_COLUMNS:
        table = column.table.name
        if column.name not in {known["name"] for known in inspector.get_columns(table)}:
            with engine.begin() as connection:
                kind = column.type.compile(engine.dialect)
                connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {column.name} {kind}"))


def create_write_engine(database_url: str) -> Engine:
    """Return an engine that can write, and create any missing tables and columns."""
    url = make_url(database_url)
    if url.get_backend_name() == "sqlite" and url.database and url.database != ":memory:":
        Path(url.database).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url)
    if url.get_backend_name() == "sqlite":
        @event.listens_for(engine, "connect")
        def _enforce_foreign_keys(connection, _record):
            connection.execute("PRAGMA foreign_keys = ON")
    Base.metadata.create_all(engine)
    _add_new_columns(engine)
    return engine


def create_read_engine(database_url: str) -> Engine:
    """Return an engine on which the database itself refuses every change."""
    url = make_url(database_url)
    backend = url.get_backend_name()
    if backend == "sqlite":
        if not url.database or url.database == ":memory:":
            raise ValueError("The read-only connection needs a database file, not an in-memory database.")
        engine = create_engine(url)

        @event.listens_for(engine, "connect")
        def _make_read_only(connection, _record):
            connection.execute("PRAGMA query_only = ON")

        return engine
    if backend == "postgresql":
        return create_engine(url, connect_args={"options": "-c default_transaction_read_only=on"})
    raise ValueError(f"Unsupported database type: {backend}. Use SQLite or PostgreSQL.")
