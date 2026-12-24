# ruff: noqa: SLF001
"""CopilotKit dashboard example: page state, the agent and its tools."""

import json
from collections.abc import Iterator
from typing import Any

import pytest
from _model_test_support import ModelScript
from fastapi import FastAPI
from fastapi.testclient import TestClient

from appkit_auth.fastapi import require_session
from appkit_auth.users import User
from appkit_copilotkit import GENERATIVE_UI_TOOL, is_card
from appkit_copilotkit.backend.runtime import AgentRegistry, create_copilotkit_router
from appkit_copilotkit_demo.sales_dashboard.agent import (
    CARD_TOOL,
    DASHBOARD_AGENT_ID,
    dashboard_registration,
)
from appkit_copilotkit_demo.sales_dashboard.data import (
    ALL_REGIONS,
    DEFAULT_YEAR,
    build_dashboard,
)
from appkit_copilotkit_demo.sales_dashboard.state import DashboardPageState
from appkit_copilotkit_demo.shared.run_status import MAX_LOG_ENTRIES, RunStatusMixin

_REAL = DashboardPageState.__dict__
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
    _log = RunStatusMixin._log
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
# The dashboard agent behind the runtime router
# ---------------------------------------------------------------------------
@pytest.fixture
def client(script: ModelScript) -> Iterator[TestClient]:
    registry = AgentRegistry()
    registry.register(dashboard_registration())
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


def _result(events: list[dict]) -> str:
    return [e["content"] for e in events if e["type"] == "TOOL_CALL_RESULT"][-1]


class TestDashboardAgent:
    def test_builds_the_default_dashboard(
        self, client: TestClient, script: ModelScript
    ) -> None:
        script.call("build_dashboard")
        events = _events(client, "show the sales dashboard")
        expected = build_dashboard(ALL_REGIONS, DEFAULT_YEAR)
        assert _snapshot(events) == expected.model_dump(mode="json")
        assert _reply(events).startswith(f"{ALL_REGIONS} {DEFAULT_YEAR}: revenue")
        assert f"(area chart): {ALL_REGIONS}" in script.instructions

    def test_keeps_region_year_and_chart_type(
        self, client: TestClient, script: ModelScript
    ) -> None:
        script.call("build_dashboard", year=2022)
        snapshot = _snapshot(_events(client, "now 2022", state=_europe("bar")))
        assert snapshot is not None
        assert (snapshot["region"], snapshot["year"], snapshot["chart_type"]) == (
            "Europe",
            2022,
            "bar",
        )

    @pytest.mark.parametrize("tool", ["build_dashboard", "sales_figures", CARD_TOOL])
    @pytest.mark.parametrize(
        ("region", "year", "reply"),
        [
            ("Europe", 2031, "I only have data from 2020 to 2026."),
            ("Mars", 2025, "I don't know the region Mars."),
        ],
    )
    def test_rejects_unknown_data(
        self,
        client: TestClient,
        script: ModelScript,
        tool: str,
        region: str,
        year: int,
        reply: str,
    ) -> None:
        script.call(tool, region=region, year=year)
        events = _events(client, "x")
        assert _snapshot(events) is None
        assert _reply(events).startswith(reply)

    def test_sales_figures_do_not_change_the_page(
        self, client: TestClient, script: ModelScript
    ) -> None:
        script.call("sales_figures", region="asia", year=2024)
        events = _events(client, "x", state=_europe())
        assert _snapshot(events) is None
        figures = json.loads(_result(events))
        assert (figures["region"], figures["year"]) == ("Asia Pacific", 2024)
        assert len(figures["monthly"]) == 12

    def test_designs_its_own_card(
        self, client: TestClient, script: ModelScript
    ) -> None:
        spec = {"type": "text", "props": {}, "children": ["Europe leads"]}
        script.call(GENERATIVE_UI_TOOL, spec=spec, summary="Comparison")
        card = json.loads(_result(_events(client, "compare")))
        assert is_card(card)
        assert card["summary"] == "Comparison"

    def test_set_chart_type(self, client: TestClient, script: ModelScript) -> None:
        script.call("set_chart_type", chart_type="line")
        events = _events(client, "line chart", state=_europe())
        snapshot = _snapshot(events)
        assert snapshot is not None
        assert snapshot["chart_type"] == "line"

    def test_chart_type_needs_a_dashboard(
        self, client: TestClient, script: ModelScript
    ) -> None:
        script.call("set_chart_type", chart_type="bar")
        events = _events(client, "bar chart")
        assert _snapshot(events) is None
        assert _reply(events).startswith("There is no dashboard yet.")

    def test_summarize(self, client: TestClient, script: ModelScript) -> None:
        script.call("summarize_dashboard")
        reply = _reply(_events(client, "summarize", state=_europe()))
        assert reply.startswith("Europe 2025: revenue")

    def test_clear_keeps_the_chart_type(
        self, client: TestClient, script: ModelScript
    ) -> None:
        script.call("clear_dashboard")
        snapshot = _snapshot(_events(client, "clear", state=_europe("bar")))
        assert snapshot is not None
        assert (snapshot["kpis"], snapshot["chart_type"]) == ([], "bar")

    @pytest.mark.parametrize(
        ("state", "place"),
        [(_europe(), "Europe · 2025"), ({}, f"{ALL_REGIONS} · {DEFAULT_YEAR}")],
    )
    def test_show_card_answers_in_the_chat(
        self, client: TestClient, script: ModelScript, state: dict, place: str
    ) -> None:
        script.call(CARD_TOOL, topic="products")
        events = _events(client, "chart of revenue by product", state=state)
        assert _snapshot(events) is None
        card = json.loads(_result(events))
        assert is_card(card)
        assert card["summary"] == f"Revenue by product · {place}"
        assert card["tree"]["$tag"] == "Card"
