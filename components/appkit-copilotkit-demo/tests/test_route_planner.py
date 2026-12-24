# ruff: noqa: SLF001
"""CopilotKit route example: page state, the agent and its tools."""

import json
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any

import httpx2
import pytest
from _model_test_support import ModelScript
from _route_test_support import ROAD_PATH
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic_ai.ui import StateDeps

from appkit_auth.fastapi import require_session
from appkit_auth.users import User
from appkit_copilotkit.backend.runtime import AgentRegistry, create_copilotkit_router
from appkit_copilotkit_demo.route_planner.agent import (
    CONFIRM_CLEAR_ROUTE_TOOL,
    ROUTE_AGENT_ID,
    SEARCH_DOWN,
    SHOW_PLACE_TOOL,
    add_stop,
    plan_route,
    route_registration,
)
from appkit_copilotkit_demo.route_planner.places import find_place
from appkit_copilotkit_demo.route_planner.state import SHOW_PLACE, RoutePageState
from appkit_copilotkit_demo.route_planner.trip import DEFAULT_BOUNDS, TripState
from appkit_copilotkit_demo.route_planner.ui import CONFIRM_CLEAR_ROUTE
from appkit_copilotkit_demo.shared.run_status import MAX_LOG_ENTRIES, RunStatusMixin

_REAL = RoutePageState.__dict__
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
    _log = RunStatusMixin._log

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
    async def test_moves_the_map_and_resolves(self, state: _Stub) -> None:
        event = await _handler("handle_tool_call")(
            state, "c1", SHOW_PLACE_TOOL, {"place": "Wien"}, None
        )
        (west, south), (east, north) = state.bounds
        assert west < 16.3738 < east
        assert south < 48.2082 < north
        assert "resolve" in _call_args(event)

    @pytest.mark.usefixtures("broken_routing")
    async def test_rejects_when_the_search_is_down(self, state: _Stub) -> None:
        event = await _handler("handle_tool_call")(
            state, "c1", SHOW_PLACE_TOOL, {"place": "Erfurt"}, None
        )
        assert "reject" in _call_args(event)

    @pytest.mark.usefixtures("road_routing")
    async def test_rejects_unknown_place(self, state: _Stub) -> None:
        event = await _handler("handle_tool_call")(
            state, "c1", SHOW_PLACE_TOOL, {"place": "Atlantis"}, None
        )
        assert "reject" in _call_args(event)
        assert state.bounds == DEFAULT_BOUNDS

    async def test_rejects_unknown_tool(self, state: _Stub) -> None:
        event = await _handler("handle_tool_call")(state, "c1", "other", {}, None)
        assert "reject" in _call_args(event)

    async def test_skips_expired_call(self, state: _Stub) -> None:
        event = await _handler("handle_tool_call")(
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
# The route agent behind the runtime router
# ---------------------------------------------------------------------------
@pytest.fixture
def client(
    road_routing: list[httpx2.Request], script: ModelScript
) -> Iterator[TestClient]:
    registry = AgentRegistry()
    registry.register(route_registration())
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
    def test_plan_route(self, client: TestClient, script: ModelScript) -> None:
        script.call("plan_route", places=["Hamburg", "Erfurt, Germany", "München"])
        events = _events(client, [_user("plan a trip")])
        snapshot = _snapshot(events)
        assert _names(snapshot) == ["Hamburg", "Erfurt", "Munich"]
        assert snapshot is not None
        assert (snapshot["path"], snapshot["distance_km"]) == (ROAD_PATH, 600)
        assert "600 km, about 6 h 00 min (by road)" in _reply(events)

    def test_model_sees_the_route_after_each_change(
        self, client: TestClient, script: ModelScript
    ) -> None:
        _events(client, [_user("hello")], state=_state("kiel", "munich"))
        assert "Current route: Kiel → Munich" in script.instructions
        script.call("add_stop", place="Erfurt")
        _events(client, [_user("via Erfurt")], state=_state("kiel", "munich"))
        assert "Current route: Kiel → Erfurt → Munich" in script.instructions

    def test_unknown_place(self, client: TestClient, script: ModelScript) -> None:
        script.call("plan_route", places=["Hamburg", "Atlantis"])
        events = _events(client, [_user("go")])
        assert _snapshot(events) is None
        assert _reply(events).startswith("I could not find Atlantis.")

    async def test_plan_route_needs_two_places(self) -> None:
        ctx = SimpleNamespace(deps=StateDeps(TripState()))
        reply = await plan_route(ctx, ["kiel"])
        assert reply == "A route needs a start and a destination."

    @pytest.mark.usefixtures("broken_routing")
    async def test_search_down_keeps_the_route(self) -> None:
        trip = TripState.model_validate(_state("kiel", "munich"))
        ctx = SimpleNamespace(deps=StateDeps(trip))
        assert await plan_route(ctx, ["kiel", "Erfurt"]) == SEARCH_DOWN
        assert await add_stop(ctx, "Erfurt") == SEARCH_DOWN
        assert len(trip.stops) == 2

    @pytest.mark.parametrize(
        ("stops", "args", "names"),
        [
            (["kiel", "munich"], {}, ["Kiel", "Leipzig", "Munich"]),
            (["kiel", "munich"], {"position": 1}, ["Leipzig", "Kiel", "Munich"]),
            (["kiel"], {}, ["Kiel", "Leipzig"]),
        ],
    )
    def test_add_stop(
        self,
        client: TestClient,
        script: ModelScript,
        stops: list[str],
        args: dict[str, int],
        names: list[str],
    ) -> None:
        script.call("add_stop", place="Leipzig", **args)
        events = _events(client, [_user("add")], state=_state(*stops))
        assert _names(_snapshot(events)) == names

    @pytest.mark.parametrize(
        ("place", "reply"),
        [("kiel", "Kiel is already"), ("Atlantis", "I could not find Atlantis.")],
    )
    def test_add_known_or_unknown_stop(
        self, client: TestClient, script: ModelScript, place: str, reply: str
    ) -> None:
        script.call("add_stop", place=place)
        events = _events(client, [_user("add")], state=_state("kiel", "munich"))
        assert _reply(events).startswith(reply)

    def test_remove_stop(self, client: TestClient, script: ModelScript) -> None:
        state = _state("kiel", "leipzig", "munich")
        script.call("remove_stop", place="Leipzig")
        events = _events(client, [_user("skip Leipzig")], state=state)
        assert _names(_snapshot(events)) == ["Kiel", "Munich"]
        script.call("remove_stop", place="Paris")
        events = _events(client, [_user("skip Paris")], state=state)
        assert _reply(events) == "Paris is not on the route."

    def test_reverse(self, client: TestClient, script: ModelScript) -> None:
        script.call("reverse_route")
        events = _events(client, [_user("back")], state=_state("kiel", "munich"))
        assert _names(_snapshot(events)) == ["Munich", "Kiel"]
        script.call("reverse_route")
        events = _events(client, [_user("back")], state=_state("kiel"))
        assert _reply(events) == "There is no route to reverse."

    def test_summary(self, client: TestClient, script: ModelScript) -> None:
        script.call("route_summary")
        events = _events(client, [_user("how far")], state=_state("kiel"))
        assert _reply(events).startswith("Only a start is set: Kiel.")

    def test_show_place_is_a_frontend_tool(
        self, client: TestClient, script: ModelScript
    ) -> None:
        script.call(SHOW_PLACE_TOOL, place="Vienna")
        events = _events(client, [_user("show Wien")], tools=[_spec(SHOW_PLACE)])
        start = next(e for e in events if e["type"] == "TOOL_CALL_START")
        assert start["toolCallName"] == SHOW_PLACE_TOOL
        history = _tool_history(
            "show Wien", start, '{"place": "Vienna"}', "The map now shows Vienna."
        )
        second = _events(client, history, tools=[_spec(SHOW_PLACE)])
        assert _reply(second) == "The map now shows Vienna."

    def test_clear_after_approval(
        self, client: TestClient, script: ModelScript
    ) -> None:
        tools = [_spec(CONFIRM_CLEAR_ROUTE)]
        state = _state("kiel", "munich")
        script.call(CONFIRM_CLEAR_ROUTE_TOOL, message="Sure?")
        first = _events(client, [_user("clear")], tools=tools, state=state)
        call = next(e for e in first if e["type"] == "TOOL_CALL_START")
        assert call["toolCallName"] == CONFIRM_CLEAR_ROUTE_TOOL
        approved = _tool_history("clear", call, '{"message": "Sure?"}', "approved")
        script.call("clear_route")
        snapshot = _snapshot(_events(client, approved, tools=tools, state=state))
        assert snapshot == TripState().model_dump(mode="json")
