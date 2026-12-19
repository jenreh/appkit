# ruff: noqa: SLF001
"""CopilotKit route example: page state, the scripted agent and its tools."""

import json
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import httpx2
import pytest
from _route_test_support import ROAD_PATH
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic_ai.messages import ToolReturnPart
from pydantic_ai.ui import StateDeps

from appkit_copilotkit.backend.runtime import AgentRegistry, create_copilotkit_router
from appkit_user.authentication.backend.models import User
from appkit_user.authentication.http_guard import require_session

from app.copilotkit_route_demo import (
    CONFIRM_CLEAR_ROUTE_TOOL,
    HELP_TEXT,
    ROUTE_AGENT_ID,
    SHOW_PLACE_TOOL,
    after_tool,
    plan_route,
    register_route_agent,
    tool_for_prompt,
)
from app.pages.examples.copilotkit_route_examples import (
    CONFIRM_CLEAR_ROUTE,
    MAX_LOG_ENTRIES,
    SHOW_PLACE,
    CopilotKitRouteState,
)
from app.route_planner import DEFAULT_BOUNDS, TripState, find_place

_REAL = CopilotKitRouteState.__dict__
RUN_URL = f"/api/copilotkit/agent/{ROUTE_AGENT_ID}/run"


def _handler(name: str) -> Any:
    entry = _REAL[name]
    return entry.fn if hasattr(entry, "fn") else entry


def _stop(name: str) -> dict[str, Any]:
    place = find_place(name)
    assert place is not None
    return place.model_dump()


class _Stub:
    """Plain object with the state's fields (rx.State needs a running app)."""

    _trip = _REAL["_trip"]
    _apply = _REAL["_apply"]
    _log = _REAL["_log"]

    def __init__(self) -> None:
        self.stops: list[dict[str, Any]] = []
        self.path: list[list[float]] = []
        self.distance_km = 0.0
        self.duration_min = 0.0
        self.estimated = False
        self.bounds = DEFAULT_BOUNDS
        self.routing = False
        self.run_status = "idle"
        self.tool_log: list[str] = []
        self.last_error = ""


@pytest.fixture
def state() -> _Stub:
    return _Stub()


def _call_args(event: object) -> str:
    args = dict(event.args)
    return next(str(v) for k, v in args.items() if str(k) == "function")


async def _drain(handler: Any, *args: object) -> None:
    async for _ in handler(*args):
        pass


# ---------------------------------------------------------------------------
# Page state
# ---------------------------------------------------------------------------
class TestComputedVars:
    def test_agent_state_and_summary(self, state: _Stub) -> None:
        state.stops = [_stop("kiel"), _stop("rostock")]
        state.path = [[10.1, 54.3], [12.1, 54.1]]
        state.distance_km, state.duration_min = 150, 100
        assert _REAL["agent_state"].fget(state) == {
            "stops": state.stops,
            "path": state.path,
            "distance_km": 150,
            "duration_min": 100,
            "estimated": False,
        }
        assert _REAL["summary"].fget(state).startswith("Kiel → Rostock: 150 km")
        assert _REAL["has_route"].fget(state) is True

    def test_empty(self, state: _Stub) -> None:
        assert _REAL["summary"].fget(state) == "There is no route yet."
        assert _REAL["has_route"].fget(state) is False


class TestStateChange:
    def test_new_stops_refit_the_map(self, state: _Stub) -> None:
        trip = {
            "stops": [_stop("hamburg"), _stop("munich")],
            "path": ROAD_PATH,
            "distance_km": 600,
            "duration_min": 360,
            "estimated": False,
        }
        _handler("handle_state_change")(state, trip)
        assert state.stops == trip["stops"]
        assert (state.path, state.distance_km) == (ROAD_PATH, 600)
        assert state.bounds == [[9.99, 48.14], [11.58, 53.55]]

    def test_same_stops_keep_the_view(self, state: _Stub) -> None:
        state.stops = [_stop("kiel"), _stop("rostock")]
        state.bounds = [[1.0, 2.0], [3.0, 4.0]]
        _handler("handle_state_change")(state, {"stops": state.stops, "distance_km": 9})
        assert state.bounds == [[1.0, 2.0], [3.0, 4.0]]
        assert state.distance_km == 9

    def test_invalid_state_is_ignored(self, state: _Stub) -> None:
        _handler("handle_state_change")(state, {"stops": "nope"})
        assert state.stops == []


class TestLocalEdits:
    async def test_remove_stop_reroutes(
        self, state: _Stub, road_routing: list[httpx2.Request]
    ) -> None:
        state.stops = [_stop("hamburg"), _stop("leipzig"), _stop("munich")]
        await _drain(_handler("remove_stop"), state, 1)
        assert [s["name"] for s in state.stops] == ["Hamburg", "Munich"]
        assert (state.path, state.routing) == (ROAD_PATH, False)
        assert len(road_routing) == 1

    async def test_remove_stop_ignores_bad_index(self, state: _Stub) -> None:
        state.stops = [_stop("kiel")]
        await _drain(_handler("remove_stop"), state, 4)
        assert len(state.stops) == 1

    async def test_reverse_route(
        self, state: _Stub, road_routing: list[httpx2.Request]
    ) -> None:
        state.stops = [_stop("kiel"), _stop("rostock")]
        state.bounds = [[1.0, 1.0], [2.0, 2.0]]
        await _drain(_handler("reverse_route"), state)
        assert [s["name"] for s in state.stops] == ["Rostock", "Kiel"]
        assert state.bounds == [[1.0, 1.0], [2.0, 2.0]]
        assert road_routing


class TestShowPlaceTool:
    def test_moves_the_map_and_resolves(self, state: _Stub) -> None:
        event = _handler("handle_tool_call")(
            state, "c1", SHOW_PLACE_TOOL, {"place": "Wien"}, None
        )
        (west, south), (east, north) = state.bounds
        assert west < 16.3738 < east
        assert south < 48.2082 < north
        assert "resolve" in _call_args(event)

    def test_rejects_unknown_place(self, state: _Stub) -> None:
        event = _handler("handle_tool_call")(
            state, "c1", SHOW_PLACE_TOOL, {"place": "Atlantis"}, None
        )
        assert "reject" in _call_args(event)
        assert state.bounds == DEFAULT_BOUNDS

    def test_rejects_unknown_tool(self, state: _Stub) -> None:
        event = _handler("handle_tool_call")(state, "c1", "other", {}, None)
        assert "reject" in _call_args(event)

    def test_skips_expired_call(self, state: _Stub) -> None:
        event = _handler("handle_tool_call")(
            state, "c1", SHOW_PLACE_TOOL, {"place": "Wien"}, 0
        )
        assert event is None
        assert state.bounds == DEFAULT_BOUNDS


class TestRunEvents:
    def test_run_lifecycle(self, state: _Stub) -> None:
        state.last_error = "old"
        _handler("handle_run_started")(state, {})
        assert (state.run_status, state.last_error) == ("running", "")
        _handler("handle_run_finished")(state, {})
        assert state.run_status == "success"
        _handler("handle_run_error")(state, {"message": "boom"})
        assert (state.run_status, state.last_error) == ("error", "boom")
        _handler("handle_error")(state, {"code": "x", "message": "y"})
        assert state.last_error == "x: y"
        _handler("reset_run_status")(state)
        assert (state.run_status, state.last_error) == ("idle", "")

    def test_rendered_calls_are_logged_once(self, state: _Stub) -> None:
        handler = _handler("handle_tool_rendered")
        handler(state, {"name": "t", "status": "executing", "result": None})
        for _ in range(2):
            handler(state, {"name": "t", "status": "complete", "result": "ok"})
        assert state.tool_log == ["t: ok"]
        for i in range(MAX_LOG_ENTRIES + 2):
            state._log(f"entry {i}")
        assert len(state.tool_log) == MAX_LOG_ENTRIES


# ---------------------------------------------------------------------------
# Scripted model
# ---------------------------------------------------------------------------
class TestScript:
    @pytest.mark.parametrize(
        ("prompt", "tool", "args"),
        [
            (
                "route from hamburg to munich",
                "plan_route",
                {"places": ["hamburg", "munich"]},
            ),
            (
                "plan a trip from kiel via hannover, kassel and ulm to rome please",
                "plan_route",
                {"places": ["kiel", "hannover", "kassel", "ulm", "rome"]},
            ),
            (
                "von köln über frankfurt nach münchen mit dem auto",
                "plan_route",
                {"places": ["köln", "frankfurt", "münchen"]},
            ),
            ("add a stop in leipzig", "add_stop", {"place": "leipzig"}),
            ("füge dresden hinzu", "add_stop", {"place": "dresden"}),
            ("zwischenstopp in erfurt", "add_stop", {"place": "erfurt"}),
            ("remove leipzig", "remove_stop", {"place": "leipzig"}),
            ("entferne den stop in kiel", "remove_stop", {"place": "den stop in kiel"}),
            ("show me vienna?", SHOW_PLACE_TOOL, {"place": "vienna"}),
            ("reverse the route", "reverse_route", {}),
            ("how far is it", "route_summary", {}),
            ("which places do you know", "list_places", {}),
            (
                "clear the route",
                CONFIRM_CLEAR_ROUTE_TOOL,
                {"message": "Remove the whole route?"},
            ),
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
        approved = ToolReturnPart(
            CONFIRM_CLEAR_ROUTE_TOOL, "approved", tool_call_id="c"
        )
        rejected = ToolReturnPart(
            CONFIRM_CLEAR_ROUTE_TOOL, "rejected", tool_call_id="c"
        )
        follow_up = after_tool(approved)
        assert isinstance(follow_up, dict)
        assert follow_up[0].name == "clear_route"
        assert after_tool(rejected) == "Okay, I kept the route."

    def test_other_results_are_the_reply(self) -> None:
        part = ToolReturnPart("route_summary", "Kiel → Rostock", tool_call_id="c")
        assert after_tool(part) == "Kiel → Rostock"


# ---------------------------------------------------------------------------
# The route agent behind the runtime router
# ---------------------------------------------------------------------------
@pytest.fixture
def client(road_routing: list[httpx2.Request]) -> Iterator[TestClient]:
    registry = AgentRegistry()
    register_route_agent(registry)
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


def _snapshot(events: list[dict]) -> dict | None:
    snapshots = [e["snapshot"] for e in events if e["type"] == "STATE_SNAPSHOT"]
    return snapshots[-1] if snapshots else None


def _reply(events: list[dict]) -> str:
    return "".join(e["delta"] for e in events if e["type"] == "TEXT_MESSAGE_CONTENT")


def _user(text: str) -> dict:
    return {"id": "m1", "role": "user", "content": text}


def _state(*names: str) -> dict:
    return {"stops": [_stop(name) for name in names]}


def _names(snapshot: dict | None) -> list[str]:
    assert snapshot is not None
    return [stop["name"] for stop in snapshot["stops"]]


def _tool_history(prompt: str, call: dict, args: str, result: str) -> list[dict]:
    return [
        _user(prompt),
        {
            "id": "a1",
            "role": "assistant",
            "toolCalls": [
                {
                    "id": call["toolCallId"],
                    "type": "function",
                    "function": {"name": call["toolCallName"], "arguments": args},
                }
            ],
        },
        {
            "id": "t1",
            "role": "tool",
            "toolCallId": call["toolCallId"],
            "content": result,
        },
    ]


def _spec(spec: Any) -> dict:
    return {
        "name": spec.name,
        "description": spec.description,
        "parameters": spec.parameters,
    }


class TestRouteAgent:
    def test_plan_route(self, client: TestClient) -> None:
        events = _events(client, [_user("route from Hamburg via Leipzig to München")])
        snapshot = _snapshot(events)
        assert _names(snapshot) == ["Hamburg", "Leipzig", "Munich"]
        assert snapshot is not None
        assert (snapshot["path"], snapshot["distance_km"]) == (ROAD_PATH, 600)
        assert "600 km, about 6 h 00 min (by road)" in _reply(events)

    def test_plan_route_with_unknown_place(self, client: TestClient) -> None:
        events = _events(client, [_user("route from Hamburg to Atlantis")])
        assert _snapshot(events) is None
        assert _reply(events).startswith("I don't know atlantis.")

    async def test_plan_route_needs_two_places(self) -> None:
        ctx = SimpleNamespace(deps=StateDeps(TripState()))
        reply = await plan_route(ctx, ["kiel"])
        assert reply == "A route needs a start and a destination."

    def test_add_stop_goes_before_destination(self, client: TestClient) -> None:
        events = _events(
            client, [_user("add a stop in Leipzig")], state=_state("kiel", "munich")
        )
        assert _names(_snapshot(events)) == ["Kiel", "Leipzig", "Munich"]

    def test_add_stop_to_short_route_appends(self, client: TestClient) -> None:
        events = _events(client, [_user("add Rostock")], state=_state("kiel"))
        assert _names(_snapshot(events)) == ["Kiel", "Rostock"]

    def test_add_known_or_unknown_stop(self, client: TestClient) -> None:
        state = _state("kiel", "munich")
        events = _events(client, [_user("add kiel")], state=state)
        assert _reply(events) == "Kiel is already on the route. "
        events = _events(client, [_user("add atlantis")], state=state)
        assert _reply(events).startswith("I don't know atlantis.")

    def test_remove_stop(self, client: TestClient) -> None:
        state = _state("kiel", "leipzig", "munich")
        events = _events(client, [_user("remove Leipzig")], state=state)
        assert _names(_snapshot(events)) == ["Kiel", "Munich"]
        events = _events(client, [_user("remove Paris")], state=state)
        assert _reply(events) == "paris is not on the route. "

    def test_reverse(self, client: TestClient) -> None:
        events = _events(client, [_user("reverse")], state=_state("kiel", "munich"))
        assert _names(_snapshot(events)) == ["Munich", "Kiel"]
        events = _events(client, [_user("reverse")], state=_state("kiel"))
        assert _reply(events) == "There is no route to reverse. "

    def test_summary_and_places(self, client: TestClient) -> None:
        events = _events(client, [_user("how far")], state=_state("kiel"))
        assert _reply(events).startswith("Only a start is set: Kiel.")
        events = _events(client, [_user("which places")])
        assert _reply(events).startswith("I know these places: Berlin, Hamburg")

    def test_help_for_other_prompts(self, client: TestClient) -> None:
        assert _reply(_events(client, [_user("hello")])) == HELP_TEXT + " "

    def test_show_place_is_a_frontend_tool(self, client: TestClient) -> None:
        events = _events(client, [_user("show Wien")], tools=[_spec(SHOW_PLACE)])
        start = next(e for e in events if e["type"] == "TOOL_CALL_START")
        assert start["toolCallName"] == SHOW_PLACE_TOOL
        history = _tool_history(
            "show Wien", start, '{"place": "wien"}', "The map now shows Vienna."
        )
        second = _events(client, history, tools=[_spec(SHOW_PLACE)])
        assert _reply(second) == "The map now shows Vienna. "

    def test_clear_asks_then_clears_after_approval(self, client: TestClient) -> None:
        tools = [_spec(CONFIRM_CLEAR_ROUTE)]
        state = _state("kiel", "munich")
        first = _events(client, [_user("clear")], tools=tools, state=state)
        call = next(e for e in first if e["type"] == "TOOL_CALL_START")
        assert call["toolCallName"] == CONFIRM_CLEAR_ROUTE_TOOL
        args = '{"message": "Remove the whole route?"}'
        approved = _tool_history("clear", call, args, "approved")
        snapshot = _snapshot(_events(client, approved, tools=tools, state=state))
        assert snapshot == {
            "stops": [],
            "path": [],
            "distance_km": 0.0,
            "duration_min": 0.0,
            "estimated": False,
        }
        rejected = _tool_history("clear", call, args, "rejected")
        second = _events(client, rejected, tools=tools, state=state)
        assert _reply(second) == "Okay, I kept the route. "
