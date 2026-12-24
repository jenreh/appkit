# ruff: noqa: SLF001
"""CopilotKit demo: page state handlers, the agent and its tools."""

import json
from collections.abc import Iterator
from typing import Any

import pytest
from _model_test_support import ModelScript
from fastapi import FastAPI
from fastapi.testclient import TestClient

from appkit_auth.fastapi import require_session
from appkit_auth.users import User
from appkit_copilotkit.backend.runtime import AgentRegistry, create_copilotkit_router
from appkit_copilotkit_demo.shared.run_status import MAX_LOG_ENTRIES, RunStatusMixin
from appkit_copilotkit_demo.todos.agent import CONFIRM_CLEAR_TOOL, todo_registration
from appkit_copilotkit_demo.todos.state import TodoPageState
from appkit_copilotkit_demo.todos.ui import CONFIRM_CLEAR

_REAL = TodoPageState.__dict__
RUN_URL = "/api/copilotkit/agent/default/run"


def _handler(name: str) -> Any:
    entry = _REAL[name]
    return entry.fn if hasattr(entry, "fn") else entry


class _Stub:
    """Plain object with the state's fields (rx.State needs a running app)."""

    _log = RunStatusMixin._log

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


# ---------------------------------------------------------------------------
# The demo agent behind the runtime router
# ---------------------------------------------------------------------------
@pytest.fixture
def client(script: ModelScript) -> Iterator[TestClient]:
    registry = AgentRegistry()
    registry.register(todo_registration())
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


def _todos(*texts: str) -> dict:
    return {"todos": [{"text": text, "done": False} for text in texts]}


class TestDemoAgent:
    def test_add_todo_emits_state_snapshot(
        self, client: TestClient, script: ModelScript
    ) -> None:
        script.call("add_todo", text="buy milk")
        events = _events(client, [_user("we need milk")], state=_todos("old"))
        assert _snapshots(events)[-1] == _todos("old", "buy milk")
        assert "2. [ ] buy milk" in script.instructions

    def test_complete_and_reopen(self, client: TestClient, script: ModelScript) -> None:
        state = _todos("a")
        done = {"todos": [{"text": "a", "done": True}]}
        script.call("complete_todo", number=1)
        assert _snapshots(_events(client, [_user("x")], state=state))[-1] == done
        script.call("complete_todo", number=1, done=False)
        assert _snapshots(_events(client, [_user("x")], state=done))[-1] == state
        script.call("complete_todo", number=7)
        assert _snapshots(_events(client, [_user("x")], state=state))[-1] == state

    def test_remove_todo(self, client: TestClient, script: ModelScript) -> None:
        script.call("remove_todo", text="a")
        events = _events(client, [_user("x")], state=_todos("a", "b"))
        assert _snapshots(events)[-1] == _todos("b")
        script.call("remove_todo", text="z")
        events = _events(client, [_user("x")], state=_todos("b"))
        assert _snapshots(events)[-1] == _todos("b")

    def test_server_time_and_page_context(
        self, client: TestClient, script: ModelScript
    ) -> None:
        script.call("get_server_time")
        note = {"description": "Note", "value": "short answers"}
        events = _events(client, [_user("time?")], context=[note])
        results = [e for e in events if e["type"] == "TOOL_CALL_RESULT"]
        assert results[-1]["content"].endswith("+00:00")
        assert "- Note: short answers" in script.instructions
        assert "The todo list is empty." in script.instructions

    def test_clear_asks_then_clears_after_approval(
        self, client: TestClient, script: ModelScript
    ) -> None:
        tool = {
            "name": CONFIRM_CLEAR.name,
            "description": CONFIRM_CLEAR.description,
            "parameters": CONFIRM_CLEAR.parameters,
        }
        script.call(CONFIRM_CLEAR_TOOL, message="Sure?")
        first = _events(client, [_user("clear")], tools=[tool], state=_todos("a"))
        call = next(e for e in first if e["type"] == "TOOL_CALL_START")
        assert call["toolCallName"] == CONFIRM_CLEAR_TOOL
        function = {"name": CONFIRM_CLEAR_TOOL, "arguments": '{"message": "Sure?"}'}
        call_id = call["toolCallId"]
        history = [
            _user("clear"),
            {
                "id": "a1",
                "role": "assistant",
                "toolCalls": [
                    {"id": call_id, "type": "function", "function": function}
                ],
            },
            {"id": "t1", "role": "tool", "toolCallId": call_id, "content": "approved"},
        ]
        script.call("clear_todos")
        second = _events(client, history, tools=[tool], state=_todos("a"))
        assert _snapshots(second)[-1] == {"todos": []}
