"""Databases of their own for tests, and what is in them."""

import os
import subprocess
import sys
import uuid
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import Engine, create_engine, make_url, text
from sqlalchemy.pool import NullPool

ROOT = Path(__file__).parents[2]
POSTGRES_URL = "APPKIT_TEST_POSTGRES_URL"

_SCHEMA = """
SELECT c.relname, a.attname, format_type(a.atttypid, a.atttypmod)
       || CASE WHEN a.attnotnull THEN ' NOT NULL ' ELSE ' ' END
       || coalesce(pg_get_expr(d.adbin, d.adrelid), '')
FROM pg_class c JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0
LEFT JOIN pg_attrdef d ON d.adrelid = c.oid AND d.adnum = a.attnum
WHERE c.relkind = 'r' AND NOT a.attisdropped
  AND c.relnamespace = 'public'::regnamespace
UNION ALL
SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid)
FROM pg_constraint
WHERE contype <> 'n' AND connamespace = 'public'::regnamespace
UNION ALL
SELECT tablename, indexname, indexdef FROM pg_indexes WHERE schemaname = 'public'
UNION ALL
SELECT d.refobjid::regclass::text, c.relname, 'sequence'
FROM pg_class c JOIN pg_depend d ON d.objid = c.oid AND d.deptype = 'a'
WHERE c.relkind = 'S' AND c.relnamespace = 'public'::regnamespace
"""


@contextmanager
def new_database() -> Generator[Engine]:
    """An empty database, which is deleted afterwards."""
    url = make_url(os.environ[POSTGRES_URL])
    name = f"appkit_test_{uuid.uuid4().hex[:12]}"
    admin = create_engine(url, isolation_level="AUTOCOMMIT", poolclass=NullPool)
    with admin.connect() as connection:
        connection.execute(text(f"CREATE DATABASE {name}"))
    engine = create_engine(url.set(database=name), poolclass=NullPool)
    try:
        with engine.begin() as connection:
            connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        yield engine
    finally:
        with admin.connect() as connection:
            connection.execute(text(f"DROP DATABASE {name} WITH (FORCE)"))


def run(engine: Engine, *command: str) -> subprocess.CompletedProcess[str]:
    """Runs a Python module of the app with this database."""
    url = engine.url
    database = {
        "TYPE": "postgresql",
        "HOST": url.host,
        "PORT": url.port or 5432,
        "NAME": url.database,
        "USERNAME": url.username,
        "PASSWORD": url.password,
    }
    settings = {f"APP__DATABASE__{key}": str(value) for key, value in database.items()}
    return subprocess.run(  # noqa: S603
        [sys.executable, "-m", *command],
        cwd=ROOT,
        env=os.environ | settings | {"PROFILES": "local"},
        capture_output=True,
        text=True,
        check=False,
    )


def schema_of(engine: Engine, tables: list[str]) -> list[tuple[str, ...]]:
    """Columns, defaults, constraints, indexes and sequences of the tables."""
    with engine.connect() as connection:
        rows = connection.execute(text(_SCHEMA)).all()
    return sorted(tuple(row) for row in rows if row[0] in tables)
