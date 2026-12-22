"""The database store of ``appkit-copilotkit``, faster to load a thread from."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from pydantic_ai.conversation import Conversation
from sqlalchemy.ext.asyncio import AsyncSession

from appkit_copilotkit.backend.runtime.sql_store import SqlConversationStore


class ThreadStore(SqlConversationStore):
    """Reads a thread and its messages in one database session.

    Each session costs several round trips, which add up when the database is
    not on the same host.
    """

    async def load(
        self,
        conversation_id: str,
        *,
        limit: int | None = None,
        scope: str | None = None,
    ) -> Conversation | None:
        async with self._session() as session:

            @asynccontextmanager
            async def shared() -> AsyncIterator[AsyncSession]:
                # Else a thread that changed meanwhile would be read as it was.
                session.expire_all()
                yield session

            store = SqlConversationStore(shared)
            return await store.load(conversation_id, limit=limit, scope=scope)
