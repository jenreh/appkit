# ruff: noqa: SLF001
"""CopilotKit demo: page state handlers, the scripted agent and its tools."""

import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic_ai.messages import ToolReturnPart

from appkit_copilotkit.backend.runtime import AgentRegistry, create_copilotkit_router
from appkit_user.authentication.backend.models import User
from appkit_user.authentication.http_guard import require_session

from app.copilotkit_demo import (
    CONFIRM_CLEAR_TOOL,
    after_tool,
    register_demo_agent,
    tool_for_prompt,
)
from app.pages.examples.copilotkit_examples import (
    CONFIRM_CLEAR,
    MAX_LOG_ENTRIES,
    CopilotKitDemoState,
)

_REAL = CopilotKitDemoState.__dict__
RUN_URL = "/api/copilotkit/agent/default/run"


def _handler(name: str) -> Any:
    entry = _REAL[name]
    return entry.fn if hasattr(entry, "fn") else entry


class _Stub:
    """Plain object with the state's fields (rx.State needs a running app)."""

    _log = _REAL["_log"]

    def __init__(self) -> None:
        self.accent_color = "blue"
        self.context_note = ""
        self.todos: list[dict[str, Any]] = []
        self.new_todo = ""
        self.run_status = "idle"
        self.tool_log: list[str] = []
        self.last_error = ""


@pytest.fixture
def state() -> _Stub:
    return _Stub()


def _call_args(event: object) -> str:
    args = dict(event.args)
    return next(str(v) for k, v in args.items() if str(k) == "function")


class TestToolCallHandler:
    def test_sets_color_and_resolves(self, state: _Stub) -> None:
        event = _handler("handle_tool_call")(
            state, "c1", "set_accent_color", {"color": "violet"}, None
        )
        assert state.accent_color == "violet"
        assert "resolve" in _call_args(event)

    def test_rejects_unknown_tool(self, state: _Stub) -> None:
        event = _handler("handle_tool_call")(state, "c1", "other", {}, None)
        assert "reject" in _call_args(event)

    def test_rejects_unsupported_color(self, state: _Stub) -> None:
        event = _handler("handle_tool_call")(
            state, "c1", "set_accent_color", {"color": "beige"}, None
        )
        assert "reject" in _call_args(event)
        assert state.accent_color == "blue"

    def test_skips_expired_call(self, state: _Stub) -> None:
        event = _handler("handle_tool_call")(
            state, "c1", "set_accent_color", {"color": "red"}, 0
        )
        assert event is None
        assert state.accent_color == "blue"


class TestSharedState:
    def test_agent_state_wraps_todos(self, state: _Stub) -> None:
        state.todos = [{"text": "a", "done": False}]
        assert _REAL["agent_state"].fget(state) == {"todos": state.todos}

    def test_open_todos(self, state: _Stub) -> None:
        state.todos = [{"text": "a", "done": True}, {"text": "b", "done": False}]
        assert _REAL["open_todos"].fget(state) == 1

    def test_state_change_replaces_todos(self, state: _Stub) -> None:
        _handler("handle_state_change")(
            state, {"todos": [{"text": "x", "done": False}, "junk"]}
        )
        assert state.todos == [{"text": "x", "done": False}]

    def test_add_local_todo(self, state: _Stub) -> None:
        state.new_todo = "  milk "
        _handler("add_local_todo")(state)
        assert state.todos == [{"text": "milk", "done": False}]
        assert state.new_todo == ""
        _handler("add_local_todo")(state)
        assert len(state.todos) == 1

    def test_toggle_todo(self, state: _Stub) -> None:
        state.todos = [{"text": "a", "done": False}]
        _handler("toggle_todo")(state, 0)
        assert state.todos[0]["done"] is True
        _handler("toggle_todo")(state, 5)
        assert state.todos[0]["done"] is True

    def test_setters(self, state: _Stub) -> None:
        _handler("set_context_note")(state, "note")
        _handler("set_new_todo")(state, "todo")
        assert (state.context_note, state.new_todo) == ("note", "todo")


class TestRunAndToolEvents:
    def test_run_lifecycle(self, state: _Stub) -> None:
        state.last_error = "old"
        _handler("handle_run_started")(state, {})
        assert (state.run_status, state.last_error) == ("running", "")
        _handler("handle_run_finished")(state, {"outcome": "cancelled"})
        assert state.run_status == "cancelled"
        _handler("handle_run_error")(state, {"message": "boom"})
        assert (state.run_status, state.last_error) == ("error", "boom")

    def test_provider_error(self, state: _Stub) -> None:
        _handler("handle_error")(state, {"code": "x", "message": "y"})
        assert state.last_error == "x: y"

    def test_page_load_clears_stale_error(self, state: _Stub) -> None:
        state.last_error = "runtime_info_fetch_failed: 401"
        state.run_status = "error"
        _handler("reset_run_status")(state)
        assert (state.run_status, state.last_error) == ("idle", "")

    def test_rendered_calls_are_logged_once_when_complete(self, state: _Stub) -> None:
        handler = _handler("handle_tool_rendered")
        handler(state, {"name": "t", "status": "executing", "result": None})
        handler(state, {"name": "t", "status": "complete", "result": "ok"})
        handler(state, {"name": "t", "status": "complete", "result": "ok"})
        assert state.tool_log == ["t: ok"]

    def test_log_is_bounded(self, state: _Stub) -> None:
        for i in range(MAX_LOG_ENTRIES + 3):
            state._log(f"entry {i}")
        assert len(state.tool_log) == MAX_LOG_ENTRIES
        assert state.tool_log[0] == f"entry {MAX_LOG_ENTRIES + 2}"


class TestScript:
    @pytest.mark.parametrize(
        ("prompt", "tool", "args"),
        [
            ("set the color to violet", "set_accent_color", {"color": "violet"}),
            ("farbe bitte", "set_accent_color", {"color": "teal"}),
            ("what time is it", "get_server_time", {}),
            ("add buy milk", "add_todo", {"text": "buy milk"}),
            ("done 2", "complete_todo", {"number": 2}),
            ("clear the list", CONFIRM_CLEAR_TOOL, {"message": "Remove all todos?"}),
        ],
    )
    def test_tool_for_prompt(self, prompt: str, tool: str, args: dict) -> None:
        call = tool_for_prompt(prompt)
        assert call is not None
        assert call[0].name == tool
        assert json.loads(str(call[0].json_args)) == args

    def test_plain_prompt_has_no_tool(self) -> None:
        assert tool_for_prompt("hello") is None

    def test_after_confirm(self) -> None:
        approved = ToolReturnPart(CONFIRM_CLEAR_TOOL, "approved", tool_call_id="c")
        rejected = ToolReturnPart(CONFIRM_CLEAR_TOOL, "rejected", tool_call_id="c")
        follow_up = after_tool(approved)
        assert isinstance(follow_up, dict)
        assert follow_up[0].name == "clear_todos"
        assert after_tool(rejected) == "Okay, I kept your todos."

    def test_after_other_tool(self) -> None:
        part = ToolReturnPart("get_server_time", "12:00", tool_call_id="c")
        assert after_tool(part) == "Tool get_server_time returned: 12:00"


# ---------------------------------------------------------------------------
# The demo agent behind the runtime router
# ---------------------------------------------------------------------------
@pytest.fixture
def client() -> Iterator[TestClient]:
    registry = AgentRegistry()
    register_demo_agent(registry)
    app = FastAPI()
    app.include_router(create_copilotkit_router(registry, prefix="/api/copilotkit"))
    app.dependency_overrides[require_session] = lambda: User(
        id=1, name="Alice", is_verified=True
    )
    with TestClient(app) as test_client:
        yield test_client


def _events(client: TestClient, messages: list[dict], **extra: object) -> list[dict]:
    body = {
        "threadId": "t1",
        "runId": "r1",
        "state": {},
        "messages": messages,
        "tools": [],
        "context": [],
        "forwardedProps": {},
        **extra,
    }
    text = client.post(RUN_URL, json=body).text
    return [
        json.loads(line.removeprefix("data: "))
        for line in text.splitlines()
        if line.startswith("data: ")
    ]


def _snapshots(events: list[dict]) -> list[dict]:
    return [e["snapshot"] for e in events if e["type"] == "STATE_SNAPSHOT"]


def _user(text: str) -> dict:
    return {"id": "m1", "role": "user", "content": text}


class TestDemoAgent:
    def test_add_todo_emits_state_snapshot(self, client: TestClient) -> None:
        events = _events(
            client,
            [_user("add buy milk")],
            state={"todos": [{"text": "old", "done": False}]},
        )
        assert _snapshots(events)[-1] == {
            "todos": [
                {"text": "old", "done": False},
                {"text": "buy milk", "done": False},
            ]
        }

    def test_complete_todo(self, client: TestClient) -> None:
        state = {"todos": [{"text": "a", "done": False}]}
        events = _events(client, [_user("done 1")], state=state)
        assert _snapshots(events)[-1] == {"todos": [{"text": "a", "done": True}]}
        events = _events(client, [_user("done 7")], state=state)
        assert _snapshots(events)[-1] == state

    def test_clear_asks_then_clears_after_approval(self, client: TestClient) -> None:
        tool = {
            "name": CONFIRM_CLEAR.name,
            "description": CONFIRM_CLEAR.description,
            "parameters": CONFIRM_CLEAR.parameters,
        }
        state = {"todos": [{"text": "a", "done": False}]}
        first = _events(client, [_user("clear")], tools=[tool], state=state)
        call = next(e for e in first if e["type"] == "TOOL_CALL_START")
        assert call["toolCallName"] == CONFIRM_CLEAR_TOOL

        history = [
            _user("clear"),
            {
                "id": "a1",
                "role": "assistant",
                "toolCalls": [
                    {
                        "id": call["toolCallId"],
                        "type": "function",
                        "function": {
                            "name": CONFIRM_CLEAR_TOOL,
                            "arguments": '{"message": "Remove all todos?"}',
                        },
                    }
                ],
            },
            {
                "id": "t1",
                "role": "tool",
                "toolCallId": call["toolCallId"],
                "content": "approved",
            },
        ]
        second = _events(client, history, tools=[tool], state=state)
        assert _snapshots(second)[-1] == {"todos": []}
