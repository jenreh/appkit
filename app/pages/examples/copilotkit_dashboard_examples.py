"""CopilotKit sales dashboard example.

The agent builds a complete dashboard (KPIs, monthly revenue against the
previous year, product split, region ranking) and sends it to the page as
shared state; the page renders it with Mantine charts. Changing region, year
or chart type on the page rebuilds the dashboard locally and goes back to the
agent.
"""

import logging
from typing import Any

import reflex as rx
from pydantic import ValidationError

import appkit_mantine as mn
from appkit_copilotkit import CardRenderSpec, ToolRenderSpec
from appkit_copilotkit import copilotkit as ck

from app.copilotkit_dashboard_demo import CARD_TOOL, DASHBOARD_AGENT_ID
from app.pages.examples.copilotkit_threads import has_thread, thread_id
from app.sales_dashboard import (
    ALL_REGIONS,
    CHART_TYPES,
    DEFAULT_YEAR,
    FIRST_YEAR,
    LAST_YEAR,
    REGION_NAMES,
    DashboardState,
    build_dashboard,
    find_region,
)

logger = logging.getLogger(__name__)

MAX_LOG_ENTRIES = 8
CHART_HEIGHT = 300
YEARS = [str(year) for year in range(LAST_YEAR, FIRST_YEAR - 1, -1)]

TOOL_CARDS = [
    ToolRenderSpec(
        name="build_dashboard", title="Build dashboard", arg_fields=["region", "year"]
    ),
    ToolRenderSpec(
        name="set_chart_type", title="Chart type", arg_fields=["chart_type"]
    ),
    ToolRenderSpec(name="summarize_dashboard", title="Summary"),
    ToolRenderSpec(name="clear_dashboard", title="Clear dashboard"),
]
CHAT_CARDS = [CardRenderSpec(name=CARD_TOOL, title="Card")]

SUGGESTIONS = [
    {"title": "Sales dashboard", "message": "show the sales dashboard"},
    {"title": "Europe 2025", "message": "dashboard for Europe 2025"},
    {"title": "Bar chart", "message": "switch to a bar chart"},
    {"title": "Product chart", "message": "chart of revenue by product"},
    {"title": "KPI card", "message": "kpi card for Europe 2025"},
    {"title": "Summarize", "message": "summarize the dashboard"},
    {"title": "Clear", "message": "clear the dashboard"},
]


class CopilotKitDashboardState(rx.State):
    region: str = ""
    year: int = 0
    chart_type: str = "area"
    kpis: list[dict[str, Any]] = []
    monthly: list[dict[str, Any]] = []
    products: list[dict[str, Any]] = []
    regions: list[dict[str, Any]] = []
    run_status: str = "idle"
    tool_log: list[str] = []
    last_error: str = ""

    @rx.var
    def agent_state(self) -> dict[str, Any]:
        return self._dashboard().model_dump(mode="json")

    @rx.var
    def has_dashboard(self) -> bool:
        return len(self.kpis) > 0

    @rx.var
    def title(self) -> str:
        return f"{self.region} {self.year}" if self.kpis else "Sales dashboard"

    @rx.var
    def year_label(self) -> str:
        return str(self.year) if self.year else ""

    @rx.var
    def kpi_cards(self) -> list[dict[str, str]]:
        cards = []
        for kpi in self.kpis:
            delta = kpi.get("delta_pct")
            cards.append(
                {
                    "label": str(kpi.get("label", "")),
                    "value": str(kpi.get("value", "")),
                    "delta": "" if delta is None else f"{delta:+.1f}%",
                    "color": "teal" if (delta or 0) >= 0 else "red",
                    "compare": f"vs {self.year - 1}",
                }
            )
        return cards

    @rx.var
    def series(self) -> list[dict[str, str]]:
        return [
            {"name": "revenue", "label": self.year_label, "color": "blue.6"},
            {"name": "previous", "label": str(self.year - 1), "color": "gray.5"},
        ]

    def _dashboard(self) -> DashboardState:
        return DashboardState.model_validate(
            {
                "region": self.region,
                "year": self.year,
                "chart_type": self.chart_type,
                "kpis": self.kpis,
                "monthly": self.monthly,
                "products": self.products,
                "regions": self.regions,
            }
        )

    def _apply(self, dashboard: DashboardState) -> None:
        data = dashboard.model_dump(mode="json")
        self.region = data["region"]
        self.year = data["year"]
        self.chart_type = data["chart_type"]
        self.kpis = data["kpis"]
        self.monthly = data["monthly"]
        self.products = data["products"]
        self.regions = data["regions"]

    def _log(self, entry: str) -> None:
        if entry not in self.tool_log:
            self.tool_log = [entry, *self.tool_log][:MAX_LOG_ENTRIES]

    @rx.event
    def handle_state_change(self, state: dict[str, Any]) -> None:
        try:
            dashboard = DashboardState.model_validate(state)
        except ValidationError:
            logger.warning("Ignoring invalid dashboard state from the agent")
            return
        self._apply(dashboard)

    @rx.event
    def select_region(self, value: str) -> None:
        region = find_region(value)
        if region is not None:
            self._apply(
                build_dashboard(region, self.year or DEFAULT_YEAR, self._chart())
            )

    @rx.event
    def select_year(self, value: str) -> None:
        if value.isdigit() and FIRST_YEAR <= int(value) <= LAST_YEAR:
            region = self.region or ALL_REGIONS
            self._apply(build_dashboard(region, int(value), self._chart()))

    @rx.event
    def select_chart_type(self, value: str) -> None:
        if value in CHART_TYPES:
            self.chart_type = value

    def _chart(self) -> Any:
        return self.chart_type if self.chart_type in CHART_TYPES else "area"

    @rx.event
    def handle_tool_rendered(self, call: dict[str, Any]) -> None:
        if call.get("status") == "complete":
            self._log(f"{call.get('name')}: {call.get('result')}")

    @rx.event
    def handle_card_rendered(self, call: dict[str, Any]) -> None:
        if call.get("status") == "complete":
            self._log(f"{call.get('name')}: card sent to the chat")

    @rx.event
    def reset_run_status(self) -> None:
        """Drop a run status or error the state store kept from an earlier visit."""
        self.run_status = "idle"
        self.last_error = ""

    @rx.event
    def handle_run_started(self, _info: dict[str, Any]) -> None:
        self.run_status = "running"
        self.last_error = ""

    @rx.event
    def handle_run_finished(self, info: dict[str, Any]) -> None:
        self.run_status = str(info.get("outcome", "success"))

    @rx.event
    def handle_run_error(self, info: dict[str, Any]) -> None:
        self.run_status = "error"
        self.last_error = str(info.get("message", ""))

    @rx.event
    def handle_error(self, error: dict[str, Any]) -> None:
        self.last_error = f"{error.get('code')}: {error.get('message')}"


def _card(*children: rx.Component, **props: Any) -> rx.Component:
    return mn.paper(mn.stack(*children, gap="sm"), with_border=True, p="md", **props)


def _kpi(card: rx.Var) -> rx.Component:
    return _card(
        mn.text(card["label"].to(str), size="xs", c="dimmed", tt="uppercase", fw=600),
        mn.text(card["value"].to(str), size="xl", fw=700),
        rx.cond(
            card["delta"].to(str) != "",
            mn.group(
                mn.badge(
                    card["delta"].to(str), color=card["color"].to(str), variant="light"
                ),
                mn.text(card["compare"].to(str), size="xs", c="dimmed"),
                gap="xs",
            ),
        ),
    )


def _controls() -> rx.Component:
    return mn.group(
        mn.select(
            label="Region",
            data=list(REGION_NAMES),
            value=CopilotKitDashboardState.region,
            placeholder="Pick a region",
            on_change=CopilotKitDashboardState.select_region,
            w="200px",
        ),
        mn.select(
            label="Year",
            data=YEARS,
            value=CopilotKitDashboardState.year_label,
            placeholder="Year",
            on_change=CopilotKitDashboardState.select_year,
            w="120px",
        ),
        mn.segmented_control(
            data=[{"label": kind.title(), "value": kind} for kind in CHART_TYPES],
            value=CopilotKitDashboardState.chart_type,
            on_change=CopilotKitDashboardState.select_chart_type,
        ),
        align="flex-end",
    )


def _revenue_chart() -> rx.Component:
    props: dict[str, Any] = {
        "data": CopilotKitDashboardState.monthly,
        "data_key": "month",
        "series": CopilotKitDashboardState.series,
        "h": CHART_HEIGHT,
        "unit": " k€",
        "with_legend": True,
        "with_tooltip": True,
    }
    return _card(
        mn.text("Monthly revenue vs previous year", fw=600),
        rx.match(
            CopilotKitDashboardState.chart_type,
            ("bar", mn.bar_chart(**props)),
            ("line", mn.line_chart(curve_type="monotone", **props)),
            mn.area_chart(curve_type="monotone", with_gradient=True, **props),
        ),
    )


def _product_card() -> rx.Component:
    return _card(
        mn.text("Revenue by product (k€)", fw=600),
        mn.center(
            mn.donut_chart(
                data=CopilotKitDashboardState.products,
                size=180,
                thickness=28,
                with_tooltip=True,
                with_labels=True,
                labels_type="percent",
            ),
        ),
    )


def _region_card() -> rx.Component:
    return _card(
        mn.text("Revenue by region (k€)", fw=600),
        mn.bars_list(
            data=CopilotKitDashboardState.regions,
            bar_height=24,
            bar_gap="sm",
            value_label="k€",
        ),
    )


def _status_card() -> rx.Component:
    return _card(
        mn.group(
            mn.text("Run status:"),
            mn.badge(CopilotKitDashboardState.run_status, variant="outline"),
        ),
        mn.text("Completed tool calls", fw=600, size="sm"),
        rx.foreach(
            CopilotKitDashboardState.tool_log,
            lambda entry: mn.text(entry, size="xs", c="dimmed", line_clamp=2),
        ),
        rx.cond(
            CopilotKitDashboardState.last_error != "",
            mn.alert(
                CopilotKitDashboardState.last_error,
                color="red",
                title="CopilotKit error",
            ),
        ),
    )


def _dashboard() -> rx.Component:
    return rx.cond(
        CopilotKitDashboardState.has_dashboard,
        mn.stack(
            mn.simple_grid(
                rx.foreach(CopilotKitDashboardState.kpi_cards, _kpi),
                cols={"base": 1, "sm": 2, "lg": 4},
            ),
            mn.grid(
                mn.grid_col(_revenue_chart(), span={"base": 12, "lg": 8}),
                mn.grid_col(_product_card(), span={"base": 12, "lg": 4}),
            ),
            mn.grid(
                mn.grid_col(_region_card(), span={"base": 12, "lg": 8}),
                mn.grid_col(_status_card(), span={"base": 12, "lg": 4}),
            ),
            gap="md",
        ),
        mn.stack(
            _card(
                mn.text(
                    "No dashboard yet. Ask the agent: 'show the sales dashboard', "
                    "or pick a region above.",
                    c="dimmed",
                ),
            ),
            _status_card(),
            gap="md",
        ),
    )


def _copilot() -> rx.Component:
    return ck(
        ck.agent_context(
            description="Regions and years the sales data covers",
            value=f"Regions: {', '.join(REGION_NAMES)}. "
            f"Years: {FIRST_YEAR} to {LAST_YEAR}.",
        ),
        ck.agent_state_sync(
            agent_id=DASHBOARD_AGENT_ID,
            state=CopilotKitDashboardState.agent_state,
            on_state_change=CopilotKitDashboardState.handle_state_change,
        ),
        ck.run_events(
            agent_id=DASHBOARD_AGENT_ID,
            on_run_started=CopilotKitDashboardState.handle_run_started,
            on_run_finished=CopilotKitDashboardState.handle_run_finished,
            on_run_error=CopilotKitDashboardState.handle_run_error,
        ),
        ck.chat_suggestions(suggestions=SUGGESTIONS, agent_id=DASHBOARD_AGENT_ID),
        ck.tool_renderers(
            TOOL_CARDS,
            on_tool_call_rendered=CopilotKitDashboardState.handle_tool_rendered,
        ),
        ck.card_renderers(
            CHAT_CARDS,
            on_tool_call_rendered=CopilotKitDashboardState.handle_card_rendered,
        ),
        ck.default_tool_renderer(),
        rx.cond(
            has_thread(),
            ck.sidebar(
                agent_id=DASHBOARD_AGENT_ID,
                thread_id=thread_id(DASHBOARD_AGENT_ID),
                is_modal_default_open=True,
                labels={"modalHeaderTitle": "Sales dashboard"},
            ),
        ),
        agent_id=DASHBOARD_AGENT_ID,
        on_error=CopilotKitDashboardState.handle_error,
    )


def dashboard_tab() -> rx.Component:
    """Controls, dashboard and chat of the sales dashboard tab."""
    return mn.stack(
        mn.text(
            "Ask for a dashboard in the chat: 'show the sales dashboard', "
            "'dashboard for Europe 2025', 'now Asia', 'switch to a bar chart', "
            "'chart of revenue by product', 'kpi card', 'summarize the dashboard' "
            "or 'clear the dashboard'. The agent sends the whole dashboard to the "
            "page as shared state, and answers chart and card requests with a "
            "card of Mantine components in the chat.",
            c="dimmed",
        ),
        mn.group(
            mn.title(CopilotKitDashboardState.title, order=3),
            _controls(),
            justify="space-between",
            align="flex-end",
        ),
        _dashboard(),
        _copilot(),
        gap="md",
    )
