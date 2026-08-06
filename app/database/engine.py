"""Async database engine and session management.

SQLite (aiosqlite) is the default backend. Because everything below uses
SQLAlchemy 2.0 async APIs and portable column types, migrating to
PostgreSQL is a one-line change of ``DATABASE_URL``
(e.g. ``postgresql+asyncpg://user:pass@host/newsroom``).
"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.database.models import Base
from app.logging_config import get_logger

log = get_logger(__name__)

# Columns added after the initial schema shipped. ``create_all`` only
# creates missing *tables*, so a new column on an existing table has to be
# applied explicitly. Each entry is (table, column, DDL) and is applied
# only when the column is absent — safe to run on every startup, on both
# a fresh database and one created by an earlier version.
_ADDED_COLUMNS: tuple[tuple[str, str, str], ...] = (
    ("sources", "from_config", "BOOLEAN NOT NULL DEFAULT TRUE"),
)


def create_engine(database_url: str) -> AsyncEngine:
    if database_url.startswith("sqlite"):
        # Ensure the SQLite directory exists before connecting.
        path_part = database_url.split("///", 1)[-1]
        if path_part and path_part != ":memory:":
            Path(path_part).parent.mkdir(parents=True, exist_ok=True)
    return create_async_engine(database_url, echo=False, pool_pre_ping=True)


def create_session_factory(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


def _apply_additive_migrations(connection) -> None:
    """Add any missing columns listed in ``_ADDED_COLUMNS``.

    Runs on a synchronous connection supplied by ``run_sync``.
    """
    inspector = inspect(connection)
    tables = set(inspector.get_table_names())
    for table, column, ddl in _ADDED_COLUMNS:
        if table not in tables:
            continue  # create_all just built it, column included
        if column in {c["name"] for c in inspector.get_columns(table)}:
            continue
        connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))
        log.info("schema_column_added", table=table, column=column)


async def init_db(engine: AsyncEngine) -> None:
    """Create missing tables, then apply additive column migrations."""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_apply_additive_migrations)
