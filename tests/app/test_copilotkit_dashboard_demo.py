# ruff: noqa: SLF001
"""CopilotKit dashboard example: page state, the scripted agent and its tools."""

import json
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic_ai.messages import ToolReturnPart

import appkit_mantine as mn
from appkit_copilotkit import card_payload, is_card
from appkit_copilotkit.backend.runtime import AgentRegistry, create_copilotkit_router
from appkit_user.authentication.backend.models import User
from appkit_user.authentication.http_guard import require_session

from app.copilotkit_dashboard_demo import (
    CARD_TOOL,
    DASHBOARD_AGENT_ID,
    HELP_TEXT,
    register_dashboard_agent,
    reply_after_tool,
    tool_for_prompt,
)
from app.pages.examples.copilotkit_dashboard_examples import (
    MAX_LOG_ENTRIES,
    CopilotKitDashboardState,
)
from app.sales_dashboard import ALL_REGIONS, DEFAULT_YEAR, build_dashboard

_REAL = CopilotKitDashboardState.__dict__
RUN_URL = f"/api/copilotkit/agent/{DASHBOARD_AGENT_ID}/run"


def _handler(name: str) -> Any:
    entry = _REAL[name]
    return entry.fn if hasattr(entry, "fn") else entry


def _var(name: str, state: object) -> Any:
    return _REAL[name].fget(state)


class _Stub:
    """Plain object with the state's fields (rx.State needs a running app)."""

    _dashboard = _REAL["_dashboard"]
    _apply = _REAL["_apply"]
    _log = _REAL["_log"]
    _chart = _REAL["_chart"]

    def __init__(self) -> None:
        self.region = ""
        self.year = 0
        self.chart_type = "area"
        self.kpis: list[dict[str, Any]] = []
        self.monthly: list[dict[str, Any]] = []
        self.products: list[dict[str, Any]] = []
        self.regions: list[dict[str, Any]] = []
        self.run_status = "idle"
        self.tool_log: list[str] = []
        self.last_error = ""

    @property
    def year_label(self) -> str:
        return _var("year_label", self)


@pytest.fixture
def state() -> _Stub:
    return _Stub()


def _europe(chart_type: str = "area") -> dict[str, Any]:
    return build_dashboard("Europe", 2025, chart_type).model_dump(mode="json")


# ---------------------------------------------------------------------------
# Page state
# ---------------------------------------------------------------------------
class TestComputedVars:
    def test_empty(self, state: _Stub) -> None:
        assert _var("has_dashboard", state) is False
        assert _var("title", state) == "Sales dashboard"
        assert _var("year_label", state) == ""
        assert _var("agent_state", state)["kpis"] == []

    def test_with_dashboard(self, state: _Stub) -> None:
        _handler("handle_state_change")(state, _europe())
        assert _var("has_dashboard", state) is True
        assert _var("title", state) == "Europe 2025"
        assert _var("agent_state", state) == _europe()
        cards = _var("kpi_cards", state)
        assert cards[0]["label"] == "Revenue"
        assert cards[0]["delta"].startswith("+")
        assert cards[0]["color"] == "teal"
        assert cards[2]["delta"] == ""
        assert [s["label"] for s in _var("series", state)] == ["2025", "2024"]

    def test_negative_delta_is_red(self, state: _Stub) -> None:
        state.kpis = [{"label": "Revenue", "value": "€1k", "delta_pct": -2.5}]
        assert _var("kpi_cards", state)[0] == {
            "label": "Revenue",
            "value": "€1k",
            "delta": "-2.5%",
            "color": "red",
            "compare": "vs -1",
        }


class TestStateChange:
    def test_invalid_state_is_ignored(self, state: _Stub) -> None:
        _handler("handle_state_change")(state, {"kpis": "nope"})
        assert state.kpis == []

    def test_clear_from_agent(self, state: _Stub) -> None:
        _handler("handle_state_change")(state, _europe())
        _handler("handle_state_change")(state, {"chart_type": "bar"})
        assert (state.kpis, state.region, state.chart_type) == ([], "", "bar")


class TestLocalEdits:
    def test_select_region_builds_a_dashboard(self, state: _Stub) -> None:
        _handler("select_region")(state, "Asia Pacific")
        assert (state.region, state.year) == ("Asia Pacific", DEFAULT_YEAR)
        _handler("select_region")(state, "")
        assert state.region == "Asia Pacific"

    def test_select_year_keeps_region_and_chart(self, state: _Stub) -> None:
        _handler("handle_state_change")(state, _europe("line"))
        _handler("select_year")(state, "2022")
        assert (state.region, state.year, state.chart_type) == ("Europe", 2022, "line")

    def test_select_year_without_region_uses_all(self, state: _Stub) -> None:
        _handler("select_year")(state, "2021")
        assert (state.region, state.year) == (ALL_REGIONS, 2021)

    @pytest.mark.parametrize("value", ["", "1999", "abc"])
    def test_bad_year_is_ignored(self, state: _Stub, value: str) -> None:
        _handler("select_year")(state, value)
        assert state.kpis == []

    def test_select_chart_type(self, state: _Stub) -> None:
        _handler("select_chart_type")(state, "bar")
        _handler("select_chart_type")(state, "pie")
        assert state.chart_type == "bar"

    def test_unknown_chart_type_builds_area(self, state: _Stub) -> None:
        state.chart_type = "pie"
        _handler("select_region")(state, "Europe")
        assert state.chart_type == "area"


class TestRunEvents:
    def test_run_lifecycle(self, state: _Stub) -> None:
        _handler("handle_run_started")(state, {})
        assert state.run_status == "running"
        _handler("handle_run_finished")(state, {"outcome": "cancelled"})
        assert state.run_status == "cancelled"
        _handler("handle_run_error")(state, {"message": "boom"})
        assert (state.run_status, state.last_error) == ("error", "boom")
        _handler("handle_error")(state, {"code": "x", "message": "y"})
        assert state.last_error == "x: y"
        _handler("reset_run_status")(state)
        assert (state.run_status, state.last_error) == ("idle", "")

    def test_rendered_calls_are_logged_once(self, state: _Stub) -> None:
        handler = _handler("handle_tool_rendered")
        handler(state, {"name": "t", "status": "executing", "result": None})
        for i in range(MAX_LOG_ENTRIES + 2):
            handler(state, {"name": "t", "status": "complete", "result": i})
            handler(state, {"name": "t", "status": "complete", "result": i})
        assert len(state.tool_log) == MAX_LOG_ENTRIES
        assert state.tool_log[0] == f"t: {MAX_LOG_ENTRIES + 1}"

    def test_chart_calls_are_logged_without_data(self, state: _Stub) -> None:
        handler = _handler("handle_card_rendered")
        handler(state, {"name": CARD_TOOL, "status": "executing", "result": None})
        assert state.tool_log == []
        handler(state, {"name": CARD_TOOL, "status": "complete", "result": "{}"})
        assert state.tool_log == [f"{CARD_TOOL}: card sent to the chat"]


# ---------------------------------------------------------------------------
# Script
# ---------------------------------------------------------------------------
class TestScript:
    @pytest.mark.parametrize(
        ("prompt", "tool", "args"),
        [
            ("clear the dashboard", "clear_dashboard", {}),
            ("switch to a bar chart", "set_chart_type", {"chart_type": "bar"}),
            ("liniendiagramm bitte", "set_chart_type", {"chart_type": "line"}),
            ("area chart", "set_chart_type", {"chart_type": "area"}),
            ("summarize the dashboard", "summarize_dashboard", {}),
            ("show the sales dashboard", "build_dashboard", {}),
            (
                "dashboard for europe 2025",
                "build_dashboard",
                {"region": "Europe", "year": 2025},
            ),
            ("now asia", "build_dashboard", {"region": "Asia Pacific"}),
            ("and 2023?", "build_dashboard", {"year": 2023}),
            ("chart of revenue by product", CARD_TOOL, {"topic": "products"}),
            (
                "bar chart of revenue by region",
                CARD_TOOL,
                {"topic": "regions", "kind": "bar"},
            ),
            (
                "diagramm umsatzverlauf europa 2025",
                CARD_TOOL,
                {"topic": "monthly", "region": "Europe", "year": 2025},
            ),
            ("show me a chart", CARD_TOOL, {"topic": "monthly"}),
            ("kpi card for europe", CARD_TOOL, {"topic": "kpis", "region": "Europe"}),
            ("a pie chart", CARD_TOOL, {"topic": "products", "kind": "pie"}),
            (
                "donut of the regions",
                CARD_TOOL,
                {"topic": "regions", "kind": "donut"},
            ),
        ],
    )
    def test_tool_for_prompt(self, prompt: str, tool: str, args: dict) -> None:
        call = tool_for_prompt(prompt)
        assert call is not None
        assert call[0].name == tool
        assert json.loads(str(call[0].json_args)) == args

    @pytest.mark.parametrize("prompt", ["hello", "something nice"])
    def test_no_tool(self, prompt: str) -> None:
        assert tool_for_prompt(prompt) is None

    def test_reply_after_a_chart_names_it(self) -> None:
        card = card_payload(mn.text("x"), summary="T")
        part = ToolReturnPart(tool_name=CARD_TOOL, content=card, tool_call_id="c")
        assert reply_after_tool(part) == "Here is the card: T."
        text = ToolReturnPart(tool_name="x", content="done", tool_call_id="c")
        assert reply_after_tool(text) == "done"


# ---------------------------------------------------------------------------
# The dashboard agent behind the runtime router
# ---------------------------------------------------------------------------
@pytest.fixture
def client() -> Iterator[TestClient]:
    registry = AgentRegistry()
    register_dashboard_agent(registry)
    app = FastAPI()
    app.include_router(create_copilotkit_router(registry, prefix="/api/copilotkit"))
    app.dependency_overrides[require_session] = lambda: User(
        id=1, name="Alice", is_verified=True
    )
    with TestClient(app) as test_client:
        yield test_client


def _events(client: TestClient, prompt: str, state: dict | None = None) -> list[dict]:
    body = {
        "threadId": "t1",
        "runId": "r1",
        "state": state or {},
        "messages": [{"id": "m1", "role": "user", "content": prompt}],
        "tools": [],
        "context": [],
        "forwardedProps": {},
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


class TestDashboardAgent:
    def test_builds_the_default_dashboard(self, client: TestClient) -> None:
        events = _events(client, "show the sales dashboard")
        snapshot = _snapshot(events)
        expected = build_dashboard(ALL_REGIONS, DEFAULT_YEAR)
        assert snapshot == expected.model_dump(mode="json")
        assert _reply(events).startswith(f"{ALL_REGIONS} {DEFAULT_YEAR}: revenue")

    def test_keeps_region_year_and_chart_type(self, client: TestClient) -> None:
        snapshot = _snapshot(_events(client, "now 2022", state=_europe("bar")))
        assert snapshot is not None
        assert (snapshot["region"], snapshot["year"], snapshot["chart_type"]) == (
            "Europe",
            2022,
            "bar",
        )

    def test_rejects_unknown_year(self, client: TestClient) -> None:
        events = _events(client, "dashboard 2031")
        assert _snapshot(events) is None
        assert _reply(events) == "I only have data from 2020 to 2026. "

    def test_rejects_unknown_region_in_state(self, client: TestClient) -> None:
        state = _europe() | {"region": "Mars"}
        events = _events(client, "sales dashboard", state=state)
        assert _reply(events).startswith("I don't know the region Mars.")

    def test_set_chart_type(self, client: TestClient) -> None:
        events = _events(client, "line chart", state=_europe())
        snapshot = _snapshot(events)
        assert snapshot is not None
        assert snapshot["chart_type"] == "line"
        assert _reply(events) == "The chart is now a line chart. "

    def test_chart_type_needs_a_dashboard(self, client: TestClient) -> None:
        events = _events(client, "bar chart")
        assert _snapshot(events) is None
        assert _reply(events).startswith("There is no dashboard yet.")

    def test_summarize(self, client: TestClient) -> None:
        reply = _reply(_events(client, "summarize", state=_europe()))
        assert reply.startswith("Europe 2025: revenue")

    def test_clear_keeps_the_chart_type(self, client: TestClient) -> None:
        events = _events(client, "clear", state=_europe("bar"))
        snapshot = _snapshot(events)
        assert snapshot is not None
        assert (snapshot["kpis"], snapshot["chart_type"]) == ([], "bar")
        assert _reply(events) == "The dashboard is cleared. "

    def test_help_for_other_prompts(self, client: TestClient) -> None:
        assert _reply(_events(client, "hello")) == HELP_TEXT + " "

    def test_show_card_answers_in_the_chat(self, client: TestClient) -> None:
        events = _events(client, "chart of revenue by product", state=_europe())
        assert _snapshot(events) is None
        results = [e for e in events if e["type"] == "TOOL_CALL_RESULT"]
        card = json.loads(results[-1]["content"])
        assert is_card(card)
        title = "Revenue by product · Europe · 2025"
        assert card["summary"] == title
        assert card["tree"]["$tag"] == "Card"
        assert _reply(events) == f"Here is the card: {title}. "

    def test_show_card_without_dashboard_uses_defaults(
        self, client: TestClient
    ) -> None:
        reply = _reply(_events(client, "show me a chart"))
        title = f"Monthly revenue · {ALL_REGIONS} · {DEFAULT_YEAR}"
        assert reply == f"Here is the card: {title}. "

    def test_show_card_rejects_unknown_year(self, client: TestClient) -> None:
        reply = _reply(_events(client, "chart of products 2031"))
        assert reply == "I only have data from 2020 to 2026. "
