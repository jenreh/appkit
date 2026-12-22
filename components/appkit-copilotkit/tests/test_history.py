"""Thread history held on the server: runs save, connect restores."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from _copilotkit_test_support import FRONTEND_TOOL, run_body, sse_events
from _sql_store_support import make_sql_store
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic_ai.conversation_store import (
    ConversationStore,
    InMemoryConversationStore,
)

from appkit_auth.fastapi import require_session
from appkit_auth.users import User
from appkit_copilotkit.backend.runtime import (
    AgentRegistry,
    RunTracker,
    create_copilotkit_router,
    history_scope,
)

RUN_URL = "/api/copilotkit/agent/default/run"
CONNECT_URL = "/api/copilotkit/agent/default/connect"


@pytest.fixture(params=["memory", "sql"])
def store(request: pytest.FixtureRequest, tmp_path: Path) -> ConversationStore:
    if request.param == "memory":
        return InMemoryConversationStore()
    return make_sql_store(tmp_path / "history.db")[0]


@pytest.fixture
def history_client(
    registry: AgentRegistry,
    tracker: RunTracker,
    current_user: dict[str, User],
    store: ConversationStore,
) -> Iterator[TestClient]:
    app = FastAPI()
    app.include_router(
        create_copilotkit_router(registry, tracker=tracker, conversation_store=store)
    )
    app.dependency_overrides[require_session] = lambda: current_user["user"]
    with TestClient(app) as test_client:
        yield test_client


def _user(text: str, message_id: str = "u1") -> dict:
    return {"id": message_id, "role": "user", "content": text}


def _connect(client: TestClient, **extra: object) -> list[dict]:
    response = client.post(CONNECT_URL, json=run_body([], **extra))
    assert response.status_code == 200
    return sse_events(response.text)


def _snapshot(events: list[dict]) -> list[dict]:
    return next(e for e in events if e["type"] == "MESSAGES_SNAPSHOT")["messages"]


def test_scope_is_per_user() -> None:
    assert history_scope(7) == "user:7"


class TestHistory:
    def test_run_saves_and_connect_restores(
        self, history_client: TestClient, store: ConversationStore
    ) -> None:
        history_client.post(RUN_URL, json=run_body([_user("what time is it")]))
        events = _connect(history_client, runId="r-9")
        assert [e["type"] for e in events] == [
            "RUN_STARTED",
            "CUSTOM",
            "MESSAGES_SNAPSHOT",
            "RUN_FINISHED",
        ]
        assert (events[0]["threadId"], events[0]["runId"]) == ("thread-1", "r-9")
        messages = _snapshot(events)
        roles = [m["role"] for m in messages]
        assert roles == ["user", "assistant", "tool", "assistant"]
        assert messages[0]["content"] == "what time is it"
        assert messages[2]["content"] == "12:00"

    def test_next_run_continues_the_stored_thread(
        self, history_client: TestClient
    ) -> None:
        history_client.post(RUN_URL, json=run_body([_user("hello")]))
        # The client may send only its new turn; the server adds the stored rest.
        history_client.post(RUN_URL, json=run_body([_user("what time", "u2")]))
        messages = _snapshot(_connect(history_client))
        user_texts = [m["content"] for m in messages if m["role"] == "user"]
        assert user_texts == ["hello", "what time"]

    def test_frontend_tool_result_is_kept(self, history_client: TestClient) -> None:
        first = sse_events(
            history_client.post(
                RUN_URL, json=run_body([_user("color")], tools=[FRONTEND_TOOL])
            ).text
        )
        call = next(e for e in first if e["type"] == "TOOL_CALL_START")
        result = {
            "id": "t1",
            "role": "tool",
            "toolCallId": call["toolCallId"],
            "content": "ok",
        }
        second = sse_events(
            history_client.post(
                RUN_URL, json=run_body([result], tools=[FRONTEND_TOOL])
            ).text
        )
        text = "".join(
            e["delta"] for e in second if e["type"] == "TEXT_MESSAGE_CONTENT"
        )
        assert text == "result=ok"

    def test_other_users_get_nothing(
        self, history_client: TestClient, current_user: dict[str, User]
    ) -> None:
        history_client.post(RUN_URL, json=run_body([_user("hello")]))
        current_user["user"] = User(id=2, name="Bob", is_verified=True)
        # The run tracker still knows the owner and refuses the thread outright.
        response = history_client.post(CONNECT_URL, json=run_body([]))
        assert response.status_code == 403

    def test_store_is_scoped_without_tracker_owner(
        self,
        history_client: TestClient,
        current_user: dict[str, User],
        tracker: RunTracker,
    ) -> None:
        history_client.post(RUN_URL, json=run_body([_user("hello")]))
        tracker._owners.clear()  # noqa: SLF001 - as after a server restart
        current_user["user"] = User(id=2, name="Bob", is_verified=True)
        assert _connect(history_client) == []

    def test_unknown_thread_gives_empty_stream(
        self, history_client: TestClient
    ) -> None:
        assert _connect(history_client) == []

    def test_active_run_is_replayed_instead(
        self, history_client: TestClient, tracker: RunTracker
    ) -> None:
        history_client.post(RUN_URL, json=run_body([_user("hello")]))
        run = tracker.start("thread-1", 1)
        run.publish('data: {"type":"RUN_STARTED"}\n\n')
        run.close()
        events = _connect(history_client)
        # The run streams only its answer, so the earlier messages come first.
        assert [e["type"] for e in events] == ["RUN_STARTED", "MESSAGES_SNAPSHOT"]
        assert events[1]["messages"][0]["content"] == "hello"
