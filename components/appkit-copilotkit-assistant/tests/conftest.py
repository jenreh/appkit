"""A real database per test, for everything that reads the admin's tables."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import text

import appkit_copilotkit_assistant.files.entities  # noqa: F401
from appkit_commons.database.configuration import DatabaseConfig
from appkit_commons.database.entities import Base
from appkit_commons.database.session import (
    get_async_session_manager,
    get_asyncdb_session,
)
from appkit_commons.registry import service_registry

POSTGRES_URL = "APPKIT_TEST_POSTGRES_URL"
"""Names a database for tests only: they drop and create the file tables."""


@asynccontextmanager
async def _connected_to(url: str) -> AsyncIterator[None]:
    current = service_registry().get(DatabaseConfig)
    service_registry().register(current.model_copy(update={"url_override": url}))
    get_async_session_manager.cache_clear()
    try:
        yield
    finally:
        await get_async_session_manager().close()
        get_async_session_manager.cache_clear()
        service_registry().register(current)


@pytest_asyncio.fixture
async def database(tmp_path: Path) -> AsyncIterator[None]:
    """Point ``get_asyncdb_session`` at an empty SQLite file."""
    async with _connected_to(f"sqlite+aiosqlite:///{tmp_path / 'test.db'}"):
        async with get_asyncdb_session() as session:
            connection = await session.connection()
            await connection.run_sync(Base.metadata.create_all)
        yield


@pytest_asyncio.fixture
async def postgres() -> AsyncIterator[None]:
    """Empty file tables in a Postgres with pgvector."""
    url = os.environ.get(POSTGRES_URL)
    if not url:
        pytest.skip(f"{POSTGRES_URL} is not set")
    names = {"assistant_files", "assistant_file_blobs", "assistant_file_chunks"}
    files = [t for t in Base.metadata.sorted_tables if t.name in names]
    async with _connected_to(url), get_asyncdb_session() as turn:
        # Test processes that run at the same time take turns.
        await turn.execute(text("SELECT pg_advisory_xact_lock(1)"))
        async with get_asyncdb_session() as session:
            connection = await session.connection()
            await connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            await connection.run_sync(Base.metadata.drop_all, tables=files)
            await connection.run_sync(Base.metadata.create_all, tables=files)
        yield
