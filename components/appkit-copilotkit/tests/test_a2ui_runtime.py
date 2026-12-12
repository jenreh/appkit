"""A2UI over the runtime router: SSE shape, actions, context, info, history."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from _a2ui_test_support import GOOD_SPEC, make_a2ui_agent, render_args
from _copilotkit_test_support import run_body, sse_events
from _sql_store_support import make_sql_store
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic_ai.conversation_store import ConversationStore, InMemoryConversationStore

from appkit_a2ui.constants import A2UI_ACTION_MESSAGE_PREFIX
from appkit_copilotkit.backend.runtime import (
    AgentRegistration,
    AgentRegistry,
    RunTracker,
    a2ui_stream,
    build_runtime_info,
    create_copilotkit_router,
)
from appkit_copilotkit.backend.runtime.a2ui_run import (
    DROPPED_CONTEXT_DESCRIPTIONS,
    filter_context,
    inject_user_action,
    rendered_surface_ids,
)
from appkit_copilotkit.backend.runtime.router import context_instructions
from appkit_user.authentication.backend.models import User
from appkit_user.authentication.http_guard import require_session

RUN_URL = "/api/copilotkit/agent/default/run"
CONNECT_URL = "/api/copilotkit/agent/default/connect"
USER = {"id": "u1", "role": "user", "content": "show a dashboard"}


def _registry(*, a2ui: bool = True) -> AgentRegistry:
    reg = AgentRegistry()
    reg.register(AgentRegistration("default", make_a2ui_agent(), a2ui=a2ui))
    return reg


def _client(
    store: ConversationStore | None = None, *, a2ui: bool = True
) -> Iterator[TestClient]:
    app = FastAPI()
    app.include_router(
        create_copilotkit_router(
            _registry(a2ui=a2ui), tracker=RunTracker(), conversation_store=store
        )
    )
    app.dependency_overrides[require_session] = lambda: User(
        id=1, name="A", is_verified=True
    )
    with TestClient(app) as client:
        yield client


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    monkeypatch.setattr(a2ui_stream, "MIN_INTERVAL_S", 0.0)
    yield from _client()


@pytest.fixture(params=["memory", "sql"])
def history_client(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    monkeypatch.setattr(a2ui_stream, "MIN_INTERVAL_S", 0.0)
    store = (
        InMemoryConversationStore()
        if request.param == "memory"
        else make_sql_store(tmp_path / "h.db")[0]
    )
    yield from _client(store)


def _snapshots(events: list[dict]) -> list[dict]:
    return [e for e in events if e["type"] == "ACTIVITY_SNAPSHOT"]


def _run(client: TestClient, messages: list[dict], **extra: object) -> list[dict]:
    response = client.post(RUN_URL, json=run_body(messages, **extra))
    assert response.status_code == 200
    return sse_events(response.text)


def test_render_streams_progressive_snapshots_then_final(client: TestClient) -> None:
    events = _run(client, [USER])
    snaps = _snapshots(events)
    first = snaps[0]
    assert first["activityType"] == "a2ui-surface"
    assert first["replace"] is True
    assert first["content"] == {"status": "building"}
    assert first["messageId"].startswith("a2ui-surface-")
    assert len({s["messageId"] for s in snaps}) == 1

    with_ops = [s for s in snaps if "a2ui_operations" in s["content"]]
    sizes = [
        len(s["content"]["a2ui_operations"][1]["updateComponents"]["components"])
        for s in with_ops
    ]
    assert sizes[-1] == 5
    assert len(set(sizes)) >= 3

    types = [e["type"] for e in events]
    result_at = types.index("TOOL_CALL_RESULT")
    assert "ACTIVITY_SNAPSHOT" in types[result_at:]  # the tool's own final snapshot
    final = [e for e in events[result_at:] if e["type"] == "ACTIVITY_SNAPSHOT"][-1]
    assert final["messageId"] == first["messageId"]
    assert final["content"]["a2ui_operations"][2]["updateDataModel"]["value"] == {
        "note": "hello"
    }
    result = events[result_at]
    assert "a2ui_operations" not in result["content"]
    assert '"rendered"' in result["content"]


def test_invalid_spec_retries_and_blanks_failed_card(client: TestClient) -> None:
    events = _run(client, [{**USER, "content": "bad dashboard"}])
    contents = [s["content"] for s in _snapshots(events)]
    assert {"status": "retrying", "attempt": 2, "maxAttempts": 3} in contents
    assert {"a2ui_operations": []} in contents
    assert any(len(c.get("a2ui_operations", [])) == 3 for c in contents)
    assert events[-1]["type"] == "RUN_FINISHED"


def _history_with_surface() -> list[dict]:
    return [
        USER,
        {
            "id": "a1",
            "role": "assistant",
            "toolCalls": [
                {
                    "id": "call-render",
                    "type": "function",
                    "function": {
                        "name": "render_a2ui",
                        "arguments": render_args(GOOD_SPEC),
                    },
                }
            ],
        },
        {
            "id": "t1",
            "role": "tool",
            "toolCallId": "call-render",
            "content": '{"status": "rendered"}',
        },
    ]


def _action(**over: object) -> dict:
    action = {
        "name": "pick",
        "surfaceId": "dash",
        "sourceComponentId": "b1",
        "timestamp": "2026-12-12T10:00:00Z",
        "context": {"id": "x"},
    }
    return {"a2uiAction": {"userAction": {**action, **over}}}


def test_action_reaches_agent_as_hidden_user_message(client: TestClient) -> None:
    events = _run(client, _history_with_surface(), forwardedProps=_action())
    text = "".join(e["delta"] for e in events if e["type"] == "TEXT_MESSAGE_CONTENT")
    assert text.startswith("action-seen:" + A2UI_ACTION_MESSAGE_PREFIX)
    assert '"name": "pick"' in text


def test_action_for_unknown_surface_is_ignored(client: TestClient) -> None:
    events = _run(
        client, _history_with_surface(), forwardedProps=_action(surfaceId="nope")
    )
    text = "".join(e["delta"] for e in events if e["type"] == "TEXT_MESSAGE_CONTENT")
    assert "action-seen" not in text


def test_inject_is_idempotent_per_run() -> None:
    from ag_ui.core import RunAgentInput

    def make() -> RunAgentInput:
        return RunAgentInput.model_validate(
            run_body(_history_with_surface(), forwardedProps=_action())
        )

    run_input = make()
    assert rendered_surface_ids(run_input) == {"dash"}
    assert inject_user_action(run_input) is True
    count = len(run_input.messages)
    assert inject_user_action(run_input) is False
    assert len(run_input.messages) == count
    assert run_input.messages[-1].name.startswith("a2ui_action_context_")
    again = make()
    inject_user_action(again)
    assert again.messages[-1].id == run_input.messages[-1].id

    invalid = RunAgentInput.model_validate(
        run_body(_history_with_surface(), forwardedProps=_action(name=""))
    )
    assert inject_user_action(invalid) is False
    plain = RunAgentInput.model_validate(run_body([USER]))
    assert inject_user_action(plain) is False


def test_context_dedup_for_a2ui_agents() -> None:
    from ag_ui.core import Context

    ctx = [Context(description=d, value="x") for d in DROPPED_CONTEXT_DESCRIPTIONS]
    ctx.append(Context(description="A2UI catalog capabilities: available", value="c"))
    ctx.append(Context(description="Theme", value="dark"))
    kept = filter_context(ctx, a2ui=True)
    assert [c.description for c in kept] == [
        "A2UI catalog capabilities: available",
        "Theme",
    ]
    assert len(filter_context(ctx, a2ui=False)) == len(ctx)
    assert "schema" not in (context_instructions(kept) or "")


def test_info_flags() -> None:
    info = build_runtime_info(_registry())
    assert info["a2uiEnabled"] is True
    assert info["a2ui"] == {"enabled": True, "agents": ["default"]}
    plain = build_runtime_info(_registry(a2ui=False))
    assert plain["a2uiEnabled"] is False
    assert "a2ui" not in plain


def test_history_rebuilds_surface_activity(history_client: TestClient) -> None:
    run_events = _run(history_client, [USER])
    mid = _snapshots(run_events)[0]["messageId"]
    _run(history_client, [{**USER, "id": "u2", "content": "update it"}])

    response = history_client.post(
        CONNECT_URL, json={"threadId": "thread-1", "runId": "r9"}
    )
    snapshot = next(
        e for e in sse_events(response.text) if e["type"] == "MESSAGES_SNAPSHOT"
    )
    activities = [m for m in snapshot["messages"] if m["role"] == "activity"]
    assert [a["id"] for a in activities] == [mid]
    assert activities[0]["activityType"] == "a2ui-surface"
    ops = activities[0]["content"]["a2ui_operations"]
    assert ops[2]["updateDataModel"]["value"] == {"note": "changed"}


def test_history_hides_action_messages(history_client: TestClient) -> None:
    run_events = _run(history_client, [USER])
    thread = history_client.post(
        CONNECT_URL, json={"threadId": "thread-1", "runId": "r"}
    )
    messages = next(
        e for e in sse_events(thread.text) if e["type"] == "MESSAGES_SNAPSHOT"
    )["messages"]
    _run(history_client, messages, forwardedProps=_action(), runId="run-2")
    again = history_client.post(
        CONNECT_URL, json={"threadId": "thread-1", "runId": "r2"}
    )
    shown = next(e for e in sse_events(again.text) if e["type"] == "MESSAGES_SNAPSHOT")[
        "messages"
    ]
    assert not any(
        m["role"] == "user"
        and str(m.get("content", "")).startswith(A2UI_ACTION_MESSAGE_PREFIX)
        for m in shown
    )
    assert any("a2ui-surface" in m["id"] for m in shown if m["role"] == "activity")
    assert run_events
