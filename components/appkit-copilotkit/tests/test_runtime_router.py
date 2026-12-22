"""The Python runtime against the CopilotKit wire contract."""

import json
from pathlib import Path

import pytest
from _copilotkit_test_support import FRONTEND_TOOL, run_body, sse_events
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from appkit_auth.fastapi import require_session
from appkit_auth.users import User
from appkit_copilotkit.backend.runtime import (
    AgentRegistry,
    RunTracker,
    build_runtime_info,
    create_copilotkit_router,
)
from appkit_copilotkit.backend.runtime.agent_run import context_instructions
from appkit_copilotkit.constants import COPILOTKIT_VERSION

FIXTURE = Path(__file__).parent / "fixtures" / "ts_runtime_info_1.91.0.json"
CONNECT_URL = "/api/copilotkit/agent/default/connect"
RUN_URL = "/api/copilotkit/agent/default/run"


def _run(client: TestClient, body: dict) -> list[dict]:
    response = client.post(RUN_URL, json=body)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    return sse_events(response.text)


def _text(events: list[dict]) -> str:
    return "".join(e["delta"] for e in events if e["type"] == "TEXT_MESSAGE_CONTENT")


class TestInfo:
    def test_matches_ts_runtime_shape(self, client: TestClient) -> None:
        ts_info = json.loads(FIXTURE.read_text())
        info = client.get("/api/copilotkit/info").json()

        assert set(info) == set(ts_info)
        assert set(info["threadEndpoints"]) == set(ts_info["threadEndpoints"])
        assert set(info["agents"]["default"]) == set(ts_info["agents"]["default"])
        assert info["mode"] == ts_info["mode"] == "sse"
        assert info["version"] == ts_info["version"] == COPILOTKIT_VERSION

    def test_runtime_only_features_are_off(self, registry: AgentRegistry) -> None:
        info = build_runtime_info(registry)
        assert not any(info["threadEndpoints"].values())
        assert info["suggestions"] is False
        assert info["a2uiEnabled"] is False
        assert info["audioFileTranscriptionEnabled"] is False


class TestRun:
    def test_streams_text(self, client: TestClient) -> None:
        events = _run(client, run_body([{"id": "m1", "role": "user", "content": "hi"}]))
        types = [e["type"] for e in events]
        assert types[0] == "RUN_STARTED"
        assert types[-1] == "RUN_FINISHED"
        assert "TEXT_MESSAGE_CONTENT" in types

    def test_unknown_agent_returns_runtime_error_shape(
        self, client: TestClient
    ) -> None:
        response = client.post("/api/copilotkit/agent/nope/run", json=run_body([]))
        assert response.status_code == 404
        assert response.json() == {
            "error": "Agent not found",
            "message": "Agent 'nope' does not exist",
        }

    def test_frontend_tool_round_trip(self, client: TestClient) -> None:
        user = {"id": "m1", "role": "user", "content": "set color"}
        first = _run(client, run_body([user], tools=[FRONTEND_TOOL]))
        start = next(e for e in first if e["type"] == "TOOL_CALL_START")
        args = "".join(e["delta"] for e in first if e["type"] == "TOOL_CALL_ARGS")
        assert start["toolCallName"] == "set_color"
        assert json.loads(args) == {"color": "red"}
        assert first[-1]["type"] == "RUN_FINISHED"
        assert not any(e["type"] == "TOOL_CALL_RESULT" for e in first)

        call_id = start["toolCallId"]
        assistant = {
            "id": "a1",
            "role": "assistant",
            "toolCalls": [
                {
                    "id": call_id,
                    "type": "function",
                    "function": {"name": "set_color", "arguments": args},
                }
            ],
        }
        tool = {"id": "t1", "role": "tool", "toolCallId": call_id, "content": "ok"}
        second = _run(
            client,
            run_body([user, assistant, tool], runId="run-2", tools=[FRONTEND_TOOL]),
        )
        assert _text(second) == "result=ok"

    def test_backend_tool_result_is_streamed(self, client: TestClient) -> None:
        events = _run(
            client, run_body([{"id": "m1", "role": "user", "content": "time"}])
        )
        result = next(e for e in events if e["type"] == "TOOL_CALL_RESULT")
        assert result["content"] == "12:00"
        assert _text(events) == "result=12:00"

    def test_agent_context_becomes_instructions(self, client: TestClient) -> None:
        context = [{"description": "note", "value": "be brief"}]
        events = _run(
            client,
            run_body([{"id": "m1", "role": "user", "content": "hi"}], context=context),
        )
        assert "- note: be brief" in _text(events)

    def test_run_is_finished_in_tracker(
        self, client: TestClient, tracker: RunTracker
    ) -> None:
        _run(client, run_body([{"id": "m1", "role": "user", "content": "hi"}]))
        assert not tracker.is_running("thread-1")

    def test_foreign_thread_is_denied(
        self, client: TestClient, current_user: dict[str, User]
    ) -> None:
        _run(client, run_body([{"id": "m1", "role": "user", "content": "hi"}]))
        current_user["user"] = User(id=2, name="Mallory", is_verified=True)
        response = client.post(RUN_URL, json=run_body([]))
        assert response.status_code == 403


class TestConnectAndStop:
    def test_connect_returns_empty_stream(self, client: TestClient) -> None:
        response = client.post(
            "/api/copilotkit/agent/default/connect", json=run_body([])
        )
        assert response.status_code == 200
        assert sse_events(response.text) == []

    def test_connect_replays_active_run(
        self, client: TestClient, tracker: RunTracker
    ) -> None:
        run = tracker.start("thread-1", 1)
        run.publish('data: {"type":"RUN_STARTED"}\n\n')
        run.close()
        response = client.post(CONNECT_URL, json=run_body([]))
        assert sse_events(response.text) == [{"type": "RUN_STARTED"}]

    def test_connect_skips_unreplayable_run(
        self, client: TestClient, tracker: RunTracker
    ) -> None:
        run = tracker.start("thread-1", 1)
        run.replayable = False
        response = client.post(CONNECT_URL, json=run_body([]))
        assert sse_events(response.text) == []

    def test_connect_foreign_thread(
        self, client: TestClient, tracker: RunTracker
    ) -> None:
        tracker.claim("thread-1", 99)
        response = client.post(CONNECT_URL, json=run_body([]))
        assert response.status_code == 403

    @pytest.mark.parametrize("body", [b"not json", b"[]", b'{"threadId": 5}'])
    def test_connect_without_thread_id(self, client: TestClient, body: bytes) -> None:
        response = client.post(
            CONNECT_URL, content=body, headers={"content-type": "application/json"}
        )
        assert response.status_code == 200
        assert response.text == ""

    def test_connect_unknown_agent(self, client: TestClient) -> None:
        response = client.post("/api/copilotkit/agent/x/connect", json=run_body([]))
        assert response.status_code == 404

    def test_stop_without_active_run(self, client: TestClient) -> None:
        response = client.post("/api/copilotkit/agent/default/stop/thread-9")
        assert response.json() == {"stopped": False}

    def test_stop_cancels_active_run(
        self, client: TestClient, tracker: RunTracker
    ) -> None:
        run = tracker.start("thread-1", 1)
        response = client.post("/api/copilotkit/agent/default/stop/thread-1")
        assert response.json() == {"stopped": True}
        assert run.token.cancelled

    def test_stop_foreign_thread(self, client: TestClient, tracker: RunTracker) -> None:
        tracker.claim("thread-1", 99)
        response = client.post("/api/copilotkit/agent/default/stop/thread-1")
        assert response.status_code == 403

    def test_stop_unknown_agent(self, client: TestClient) -> None:
        response = client.post("/api/copilotkit/agent/x/stop/thread-1")
        assert response.status_code == 404


def test_routes_require_a_session(registry: AgentRegistry) -> None:
    def deny() -> User:
        raise HTTPException(status_code=401)

    app = FastAPI()
    app.include_router(create_copilotkit_router(registry))
    app.dependency_overrides[require_session] = deny
    client = TestClient(app)
    assert client.get("/api/copilotkit/info").status_code == 401
    assert client.post(RUN_URL, json=run_body([])).status_code == 401


@pytest.mark.parametrize(
    ("context", "expected"),
    [
        ([], None),
        (
            [{"description": "a", "value": "1"}],
            "Context from the application:\n- a: 1",
        ),
    ],
)
def test_context_instructions(context: list[dict], expected: str | None) -> None:
    from ag_ui.core import Context

    assert context_instructions([Context(**c) for c in context]) == expected


def test_a_chat_that_mounts_again_knows_the_agents(client: TestClient) -> None:
    headers = client.get("/api/copilotkit/info").headers
    assert headers["cache-control"] == "private, max-age=60"
    # Another session, such as after a logout, must not get this answer.
    assert "Cookie" in headers["vary"]
