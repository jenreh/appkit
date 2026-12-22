"""A thread is read in one database session, also while another one changes it."""

from collections.abc import Iterator
from typing import Any

import pytest
from pydantic_ai.conversation import Conversation
from pydantic_ai.conversation_store import ConversationEntry, InMemoryConversationStore
from pydantic_ai.messages import ModelRequest, UserPromptPart
from sqlalchemy import event
from sqlalchemy.engine import Engine

from appkit_copilotkit.backend.database.entities import ConversationRecordEntity
from appkit_copilotkit.backend.runtime.sql_store import SqlConversationStore
from appkit_copilotkit.configuration import CopilotKitConfig
from appkit_copilotkit_assistant import setup
from appkit_copilotkit_assistant.runtime import ThreadStore

pytestmark = pytest.mark.usefixtures("database")


def conversation(*texts: str) -> Conversation:
    messages = [ModelRequest(parts=[UserPromptPart(text)]) for text in texts]
    return Conversation(messages=messages, conversation_id="t")


def texts(loaded: Conversation | None) -> list[str]:
    assert loaded is not None
    return [part.content for message in loaded.messages for part in message.parts]


@pytest.fixture
def kept_rows() -> Iterator[None]:
    """Sessions forget unused rows only when Python frees them. Here it never does."""
    rows: list[object] = []

    def keep(row: object, _context: object) -> None:
        rows.append(row)

    event.listen(ConversationRecordEntity, "load", keep)
    yield
    event.remove(ConversationRecordEntity, "load", keep)


@pytest.fixture
def transactions() -> Iterator[list[None]]:
    begun: list[None] = []

    def record(_connection: Any) -> None:
        begun.append(None)

    event.listen(Engine, "begin", record)
    yield begun
    event.remove(Engine, "begin", record)


async def test_a_thread_is_loaded_in_one_session(transactions: list[None]) -> None:
    store = ThreadStore()
    await store.save(conversation("one", "two"), scope="user:1")
    transactions.clear()
    assert texts(await store.load("t", scope="user:1")) == ["one", "two"]
    assert len(transactions) == 1


async def test_only_the_owner_loads_a_thread() -> None:
    store = ThreadStore()
    await store.save(conversation("one"), scope="user:1")
    assert await store.load("t", scope="user:2") is None
    assert await store.load("gone", scope="user:1") is None


@pytest.mark.usefixtures("kept_rows")
async def test_a_thread_rewritten_meanwhile_is_read_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    other = SqlConversationStore()
    await other.save(conversation("old"), scope="user:1")
    read_history = SqlConversationStore.read_history
    reads: list[str | None] = []

    async def read(
        self: SqlConversationStore, head_id: str | None, *, limit: int | None = None
    ) -> list[ConversationEntry]:
        reads.append(head_id)
        if len(reads) == 1:
            await other.delete("t", scope="user:1")
            await other.save(conversation("new"), scope="user:1")
        return await read_history(self, head_id, limit=limit)

    monkeypatch.setattr(SqlConversationStore, "read_history", read)
    assert texts(await ThreadStore().load("t", scope="user:1")) == ["new"]


@pytest.mark.parametrize(
    ("kind", "expected"),
    [("database", ThreadStore), ("memory", InMemoryConversationStore)],
)
def test_the_page_uses_it_for_the_database(
    monkeypatch: pytest.MonkeyPatch, kind: Any, expected: type
) -> None:
    config = CopilotKitConfig(conversation_store=kind)
    monkeypatch.setattr(setup, "copilotkit_config", lambda: config)
    assert type(setup.thread_store()) is expected
