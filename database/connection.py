"""Database connections: one that can write (imports) and one that can only read (analysis)."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.engine import make_url

from database.models import Base


def create_write_engine(database_url: str) -> Engine:
    """Return an engine for imports and create any missing tables."""
    url = make_url(database_url)
    if url.get_backend_name() == "sqlite" and url.database and url.database != ":memory:":
        Path(url.database).parent.mkdir(parents=True, exist_ok=True)
    engine = create_engine(url)
    if url.get_backend_name() == "sqlite":
        @event.listens_for(engine, "connect")
        def _enforce_foreign_keys(connection, _record):
            connection.execute("PRAGMA foreign_keys = ON")
    Base.metadata.create_all(engine)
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
