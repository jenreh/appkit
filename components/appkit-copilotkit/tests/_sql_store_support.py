"""A file-backed SQLite ``SqlConversationStore`` for tests.

Each session opens a fresh connection (``NullPool``), so the store also works
from the event loop a ``TestClient`` runs the app in.
"""

import contextlib
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, create_engine, event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from appkit_commons.database.entities import Base
from appkit_copilotkit.backend.database import (
    ConversationEntryEntity,
    ConversationRecordEntity,
)
from appkit_copilotkit.backend.runtime import SqlConversationStore

TABLES = [ConversationEntryEntity.__table__, ConversationRecordEntity.__table__]


def _enforce_foreign_keys(connection: Any, _record: Any) -> None:
    cursor = connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def make_sql_store(path: Path) -> tuple[SqlConversationStore, Engine]:
    """A store on a new SQLite file, and a sync engine to inspect its rows."""
    sync_engine = create_engine(f"sqlite:///{path}", poolclass=NullPool)
    Base.metadata.create_all(sync_engine, tables=TABLES)
    engine = create_async_engine(f"sqlite+aiosqlite:///{path}", poolclass=NullPool)
    event.listen(engine.sync_engine, "connect", _enforce_foreign_keys)
    sessions = async_sessionmaker(bind=engine, expire_on_commit=False)

    @contextlib.asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        async with sessions() as db:
            try:
                yield db
                await db.commit()
            except Exception:
                await db.rollback()
                raise

    return SqlConversationStore(session), sync_engine
