"""The ConversationStore contract, checked against both stores.

Every test in ``TestContract`` runs on ``InMemoryConversationStore`` (the
reference) and on ``SqlConversationStore``; the rest cover what only the SQL
store does: surviving a restart, encryption at rest, entry cleanup.
"""

from pathlib import Path

import pytest
from _sql_store_support import make_sql_store
from pydantic_ai import DeferredToolRequests
from pydantic_ai.conversation import Conversation
from pydantic_ai.conversation_store import (
    ConversationConflict,
    ConversationEntry,
    ConversationRecord,
    ConversationStore,
    InMemoryConversationStore,
)
from pydantic_ai.exceptions import UserError
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.usage import RunUsage
from sqlalchemy import Engine, event, text

from appkit_copilotkit.backend.runtime import (
    SqlConversationStore,
    conversation_store,
    history_scope,
)
from appkit_copilotkit.configuration import CopilotKitConfig

ALICE = history_scope(1)
BOB = history_scope(2)

CARD = {
    "appkit_card": 1,
    "tree": {"lib": "core", "tag": "Card", "props": {"p": "md"}, "children": []},
}


def _turn(prompt: str, answer: str) -> list[ModelMessage]:
    return [
        ModelRequest(parts=[UserPromptPart(content=prompt)]),
        ModelResponse(parts=[TextPart(content=answer)]),
    ]


def _card_turn() -> list[ModelMessage]:
    call = ToolCallPart(tool_name="show_card", args={"q": "sales"}, tool_call_id="c1")
    return [
        ModelRequest(parts=[UserPromptPart(content="show a card")]),
        ModelResponse(parts=[call]),
        ModelRequest(
            parts=[
                ToolReturnPart(tool_name="show_card", content=CARD, tool_call_id="c1")
            ]
        ),
        ModelResponse(parts=[TextPart(content="Here it is.")]),
    ]


@pytest.fixture(params=["memory", "sql"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> ConversationStore:
    if request.param == "memory":
        return InMemoryConversationStore()
    return make_sql_store(tmp_path / "store.db")[0]


async def _saved(
    store: ConversationStore,
    messages: list[ModelMessage],
    conversation_id: str = "t1",
    scope: str | None = ALICE,
) -> Conversation:
    conversation = Conversation(conversation_id=conversation_id, messages=messages)
    await store.save(conversation, scope=scope)
    return conversation


class TestContract:
    async def test_save_and_load_round_trip(self, store: ConversationStore) -> None:
        messages = _card_turn()
        conversation = Conversation(
            conversation_id="t1", messages=messages, usage=RunUsage(requests=2)
        )
        entries = await store.save(conversation, scope=ALICE)
        assert len(entries) == 4
        loaded = await store.load("t1", scope=ALICE)
        assert loaded is not None
        assert loaded.messages == messages
        assert loaded.usage.requests == 2
        assert loaded.revision == conversation.revision
        part = loaded.messages[2].parts[0]
        assert isinstance(part, ToolReturnPart)
        assert part.content == CARD

    async def test_unknown_conversation_loads_none(
        self, store: ConversationStore
    ) -> None:
        assert await store.load("missing") is None
        assert await store.load_entries("missing") is None

    async def test_save_appends_only_new_messages(
        self, store: ConversationStore
    ) -> None:
        await _saved(store, _turn("hi", "hello"))
        loaded = await store.load("t1", scope=ALICE)
        assert loaded is not None
        loaded.messages.extend(_turn("again", "sure"))
        new = await store.save(loaded, scope=ALICE)
        assert len(new) == 2
        entries = await store.load_entries("t1")
        assert entries is not None
        assert [e.parent_id for e in entries[1:]] == [e.id for e in entries[:-1]]
        assert entries[0].parent_id is None

    async def test_load_with_limit(self, store: ConversationStore) -> None:
        messages = [*_turn("a", "b"), *_turn("c", "d")]
        await _saved(store, messages)
        loaded = await store.load("t1", limit=3)
        assert loaded is not None
        assert loaded.messages == messages[1:]
        empty = await store.load("t1", limit=0)
        assert empty is not None
        assert empty.messages == []
        with pytest.raises(UserError):
            await store.load("t1", limit=-1)

    async def test_scope_isolation(self, store: ConversationStore) -> None:
        await _saved(store, _turn("secret", "ok"))
        assert await store.load("t1", scope=BOB) is None
        assert await store.load("t1", scope=ALICE) is not None
        with pytest.raises(ConversationConflict):
            await store.save(Conversation(conversation_id="t1"), scope=BOB)
        await store.delete("t1", scope=BOB)
        assert await store.load("t1") is not None

    async def test_stale_revision_conflicts(self, store: ConversationStore) -> None:
        await _saved(store, _turn("hi", "hello"))
        first = await store.load("t1")
        second = await store.load("t1")
        assert first is not None
        assert second is not None
        first.messages.extend(_turn("one", "1"))
        await store.save(first)
        second.messages.extend(_turn("two", "2"))
        with pytest.raises(ConversationConflict):
            await store.save(second)
        loaded = await store.load("t1")
        assert loaded is not None
        assert loaded.messages == first.messages

    async def test_new_conversation_with_taken_id_conflicts(
        self, store: ConversationStore
    ) -> None:
        await _saved(store, _turn("hi", "hello"))
        with pytest.raises(ConversationConflict):
            await _saved(store, _turn("other", "x"))

    async def test_branch_and_back(self, store: ConversationStore) -> None:
        messages = [*_turn("a", "b"), *_turn("c", "d")]
        first = await _saved(store, list(messages))
        old = await store.load_entries("t1")
        assert old is not None
        branched = await store.branch("t1", at=2, expected_revision=first.revision)
        assert branched.messages == messages[:2]
        branched.messages.extend(_turn("e", "f"))
        await store.save(branched)
        record = await store.read_record("t1")
        assert record is not None
        assert record.branches == [old[-1].id]
        back = await store.branch(
            "t1", from_entry=old[-1].id, expected_revision=branched.revision
        )
        assert back.messages == messages
        with pytest.raises(ConversationConflict):
            await store.branch("t1", at=1, expected_revision=first.revision)

    async def test_fork_shares_history(self, store: ConversationStore) -> None:
        messages = [*_turn("a", "b"), *_turn("c", "d")]
        await _saved(store, list(messages))
        fork = await store.fork("t1", at=2, new_conversation_id="t2", scope=ALICE)
        extra = _turn("x", "y")
        fork.messages.extend(extra)
        await store.save(fork)
        original = await store.load("t1")
        forked = await store.load("t2")
        assert original is not None
        assert forked is not None
        assert len(original.messages) == 4
        assert forked.messages == [*messages[:2], *extra]
        record = await store.read_record("t2")
        assert record is not None
        assert record.forked_from == "t1"
        with pytest.raises(UserError):
            await store.fork("t1", scope=BOB)

    async def test_update_title_and_metadata(self, store: ConversationStore) -> None:
        conversation = await _saved(store, _turn("hi", "hello"))
        record = await store.update(
            "t1", title="Greeting", metadata={"model": "m"}, expected_title=None
        )
        assert (record.title, record.metadata) == ("Greeting", {"model": "m"})
        assert record.revision == conversation.revision
        with pytest.raises(ConversationConflict):
            await store.update("t1", title="Other", expected_title=None)
        conversation.messages.extend(_turn("more", "ok"))
        await store.save(conversation)
        kept = await store.read_record("t1")
        assert kept is not None
        assert (kept.title, kept.metadata) == ("Greeting", {"model": "m"})
        cleared = await store.update("t1", metadata=None)
        assert cleared.metadata is None
        with pytest.raises(UserError):
            await store.update("missing", title="x")

    async def test_list_conversations(self, store: ConversationStore) -> None:
        await _saved(store, _turn("1", "1"), "t1")
        await _saved(store, _turn("2", "2"), "t2")
        await _saved(store, _turn("3", "3"), "t3", scope=BOB)
        listed = await store.list_conversations(scope=ALICE)
        assert [r.conversation_id for r in listed] == ["t2", "t1"]
        assert len(await store.list_conversations(limit=1)) == 1
        assert len(await store.list_conversations()) == 3

    async def test_delete(self, store: ConversationStore) -> None:
        await _saved(store, _turn("hi", "hello"))
        await store.delete("t1", scope=ALICE)
        assert await store.load("t1") is None
        await store.delete("t1")

    async def test_delete_keeps_a_fork_whole(self, store: ConversationStore) -> None:
        messages = [*_turn("a", "b"), *_turn("c", "d")]
        await _saved(store, list(messages))
        await store.fork("t1", at=2, new_conversation_id="t2")
        await store.delete("t1")
        forked = await store.load("t2")
        assert forked is not None
        assert forked.messages == messages[:2]

    async def test_deferred_tool_requests_round_trip(
        self, store: ConversationStore
    ) -> None:
        call = ToolCallPart(tool_name="approve", args={"x": 1}, tool_call_id="d1")
        pending = DeferredToolRequests(approvals=[call])
        conversation = Conversation(
            conversation_id="t1",
            messages=[
                ModelRequest(parts=[UserPromptPart(content="go")]),
                ModelResponse(parts=[call]),
            ],
            deferred_tool_requests=pending,
        )
        await store.save(conversation)
        loaded = await store.load("t1")
        assert loaded is not None
        assert loaded.deferred_tool_requests == pending

    async def test_write_record_with_unknown_head_conflicts(
        self, store: ConversationStore
    ) -> None:
        record = ConversationRecord(conversation_id="t9", head_id="nope")
        with pytest.raises(ConversationConflict):
            await store.write_record(record, expected_revision=None)
        assert await store.read_record("t9") is None

    async def test_write_details_checks_revision(
        self, store: ConversationStore
    ) -> None:
        await _saved(store, _turn("hi", "hello"))
        with pytest.raises(ConversationConflict):
            await store.write_details("t1", {"title": "x"}, expected_revision="old")

    async def test_delete_record_checks_revision(
        self, store: ConversationStore
    ) -> None:
        await _saved(store, _turn("hi", "hello"))
        with pytest.raises(ConversationConflict):
            await store.delete_record("t1", expected_revision="old")

    async def test_read_entry_unknown_raises(self, store: ConversationStore) -> None:
        with pytest.raises(KeyError):
            await store.read_entry("nope")
        with pytest.raises(KeyError):
            await store.read_history("nope")


class TestSqlOnly:
    async def test_history_survives_a_new_store(self, tmp_path: Path) -> None:
        store, _ = make_sql_store(tmp_path / "db.sqlite")
        messages = _card_turn()
        await _saved(store, list(messages))
        restarted, _ = make_sql_store(tmp_path / "db.sqlite")
        loaded = await restarted.load("t1", scope=ALICE)
        assert loaded is not None
        assert loaded.messages == messages

    async def test_load_reads_without_a_transaction(self, tmp_path: Path) -> None:
        store, _ = make_sql_store(tmp_path / "store.db")
        await _saved(store, _turn("hi", "hello"))
        levels: list[object] = []

        def record(_connection: object, options: dict[str, object]) -> None:
            levels.append(options.get("isolation_level"))

        event.listen(Engine, "set_connection_execution_options", record)
        try:
            assert await store.load("t1", scope=ALICE) is not None
        finally:
            event.remove(Engine, "set_connection_execution_options", record)
        assert levels == ["AUTOCOMMIT"]

    async def test_contents_are_encrypted_at_rest(self, tmp_path: Path) -> None:
        store, engine = make_sql_store(tmp_path / "db.sqlite")
        await _saved(store, _turn("my secret prompt", "ok"))
        await store.update("t1", title="secret title")
        raw = _dump(engine)
        assert "secret" not in raw
        assert "user:1" in raw

    async def test_delete_releases_unshared_entries(self, tmp_path: Path) -> None:
        store, engine = make_sql_store(tmp_path / "db.sqlite")
        first = await _saved(store, [*_turn("a", "b"), *_turn("c", "d")])
        branched = await store.branch("t1", at=2, expected_revision=first.revision)
        branched.messages.extend(_turn("e", "f"))
        await store.save(branched)
        await store.fork("t1", at=1, new_conversation_id="t2")
        assert _count(engine) == 6
        await store.delete("t1")
        assert _count(engine) == 1
        await store.delete("t2")
        assert _count(engine) == 0

    async def test_read_history_reports_a_broken_chain(self, tmp_path: Path) -> None:
        store, engine = make_sql_store(tmp_path / "db.sqlite")
        await _saved(store, [*_turn("a", "b"), *_turn("c", "d")])
        entries = await store.load_entries("t1")
        assert entries is not None
        with engine.begin() as connection:
            connection.execute(text("PRAGMA foreign_keys=OFF"))
            connection.execute(
                text("DELETE FROM copilotkit_conversation_entries WHERE id = :id"),
                {"id": entries[1].id},
            )
        assert len(await store.read_history(entries[-1].id, limit=2)) == 2
        with pytest.raises(KeyError):
            await store.read_history(entries[-1].id)

    async def test_entries_of_a_conflicting_save_are_rolled_back(
        self, tmp_path: Path
    ) -> None:
        store, engine = make_sql_store(tmp_path / "db.sqlite")
        await _saved(store, _turn("hi", "hello"))
        entry = ConversationEntry(
            parent_id=None, message=ModelRequest(parts=[UserPromptPart(content="x")])
        )
        record = ConversationRecord(conversation_id="t1", head_id=entry.id)
        with pytest.raises(ConversationConflict):
            await store.write_record(
                record, new_entries=[entry], expected_revision="stale"
            )
        with pytest.raises(ConversationConflict):
            await store.write_record(
                record, new_entries=[entry], expected_revision=None
            )
        assert _count(engine) == 2


class TestFactory:
    @pytest.mark.parametrize(
        ("kind", "expected"),
        [
            ("database", SqlConversationStore),
            ("memory", InMemoryConversationStore),
            ("none", type(None)),
        ],
    )
    def test_config_selects_the_store(self, kind: str, expected: type) -> None:
        config = CopilotKitConfig(conversation_store=kind)  # type: ignore[arg-type]
        assert isinstance(conversation_store(config), expected)

    def test_default_is_memory(self) -> None:
        assert CopilotKitConfig().conversation_store == "memory"


def _count(engine: Engine) -> int:
    with engine.connect() as connection:
        return connection.execute(
            text("SELECT count(*) FROM copilotkit_conversation_entries")
        ).scalar_one()


def _dump(engine: Engine) -> str:
    with engine.connect() as connection:
        rows = [
            *connection.execute(text("SELECT * FROM copilotkit_conversation_entries")),
            *connection.execute(text("SELECT * FROM copilotkit_conversations")),
        ]
    return " ".join(str(tuple(row)) for row in rows)
