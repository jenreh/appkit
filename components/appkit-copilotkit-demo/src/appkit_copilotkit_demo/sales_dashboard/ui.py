"""Tab of the sales dashboard demo: controls, dashboard and chat.

The agent builds a complete dashboard (KPIs, monthly revenue against the
previous year, product split, region ranking) and sends it to the page as
shared state; the page renders it with Mantine charts. Changing region, year
or chart type on the page rebuilds the dashboard locally and goes back to the
agent.
"""

from typing import Any

import reflex as rx

import appkit_mantine as mn
from appkit_copilotkit import CardRenderSpec, ToolRenderSpec
from appkit_copilotkit import copilotkit as ck
from appkit_copilotkit.ui_tools import GENERATIVE_UI_TOOL
from appkit_copilotkit_demo.sales_dashboard.agent import CARD_TOOL, DASHBOARD_AGENT_ID
from appkit_copilotkit_demo.sales_dashboard.data import (
    CHART_TYPES,
    FIRST_YEAR,
    LAST_YEAR,
    REGION_NAMES,
)
from appkit_copilotkit_demo.sales_dashboard.state import DashboardPageState
from appkit_copilotkit_demo.shared.chat import chat_sidebar, sidebar_frame
from appkit_copilotkit_demo.shared.run_status import run_status_row, tool_call_log

CHART_HEIGHT = 300
YEARS = [str(year) for year in range(LAST_YEAR, FIRST_YEAR - 1, -1)]

TOOL_CARDS = [
    ToolRenderSpec(
        name="build_dashboard", title="Build dashboard", arg_fields=["region", "year"]
    ),
    ToolRenderSpec(
        name="set_chart_type", title="Chart type", arg_fields=["chart_type"]
    ),
    ToolRenderSpec(
        name="sales_figures", title="Read figures", arg_fields=["region", "year"]
    ),
    ToolRenderSpec(name="summarize_dashboard", title="Summary"),
    ToolRenderSpec(name="clear_dashboard", title="Clear dashboard"),
]
CHAT_CARDS = [
    CardRenderSpec(name=CARD_TOOL, title="Card"),
    CardRenderSpec(name=GENERATIVE_UI_TOOL, title="Card"),
]

SUGGESTIONS = [
    {"title": "Europe 2025", "message": "Show the dashboard for Europe 2025"},
    {"title": "Compare", "message": "Compare Europe and Asia over three years"},
    {"title": "Products", "message": "Chart the revenue by product"},
    {"title": "Growth", "message": "Which region grew the most since 2022?"},
    {"title": "Summarize", "message": "Summarize the dashboard for my boss"},
]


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
            value=DashboardPageState.region,
            placeholder="Pick a region",
            on_change=DashboardPageState.select_region,
            w="200px",
        ),
        mn.select(
            label="Year",
            data=YEARS,
            value=DashboardPageState.year_label,
            placeholder="Year",
            on_change=DashboardPageState.select_year,
            w="120px",
        ),
        mn.segmented_control(
            data=[{"label": kind.title(), "value": kind} for kind in CHART_TYPES],
            value=DashboardPageState.chart_type,
            on_change=DashboardPageState.select_chart_type,
        ),
        align="flex-end",
    )


def _revenue_chart() -> rx.Component:
    props: dict[str, Any] = {
        "data": DashboardPageState.monthly,
        "data_key": "month",
        "series": DashboardPageState.series,
        "h": CHART_HEIGHT,
        "unit": " k€",
        "with_legend": True,
        "with_tooltip": True,
    }
    return _card(
        mn.text("Monthly revenue vs previous year", fw=600),
        rx.match(
            DashboardPageState.chart_type,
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
                data=DashboardPageState.products,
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
            data=DashboardPageState.regions,
            bar_height=24,
            bar_gap="sm",
            value_label="k€",
        ),
    )


def _status_card() -> rx.Component:
    return _card(
        run_status_row(DashboardPageState),
        tool_call_log(DashboardPageState, line_clamp=2),
    )


def _dashboard() -> rx.Component:
    return rx.cond(
        DashboardPageState.has_dashboard,
        mn.stack(
            mn.simple_grid(
                rx.foreach(DashboardPageState.kpi_cards, _kpi),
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
        ck.agent_state_sync(
            agent_id=DASHBOARD_AGENT_ID,
            state=DashboardPageState.agent_state,
            on_state_change=DashboardPageState.handle_state_change,
        ),
        ck.run_events(
            agent_id=DASHBOARD_AGENT_ID,
            on_run_started=DashboardPageState.handle_run_started,
            on_run_finished=DashboardPageState.handle_run_finished,
            on_run_error=DashboardPageState.handle_run_error,
        ),
        ck.chat_suggestions(suggestions=SUGGESTIONS, agent_id=DASHBOARD_AGENT_ID),
        ck.tool_renderers(
            TOOL_CARDS,
            on_tool_call_rendered=DashboardPageState.handle_tool_rendered,
        ),
        ck.card_renderers(
            CHAT_CARDS,
            on_tool_call_rendered=DashboardPageState.handle_card_rendered,
        ),
        ck.default_tool_renderer(),
        chat_sidebar(DASHBOARD_AGENT_ID, "Sales dashboard"),
        agent_id=DASHBOARD_AGENT_ID,
        on_error=DashboardPageState.handle_error,
    )


def dashboard_tab() -> rx.Component:
    """Controls, dashboard and chat of the sales dashboard tab."""
    return mn.stack(
        mn.text(
            "Ask anything about the sales data (example data): 'show Europe "
            "2025', 'compare Europe and Asia over three years', 'which region "
            "grew the most?'. The agent sends the whole dashboard to the page "
            "as shared state, and answers questions with cards of Mantine "
            "components in the chat.",
            c="dimmed",
        ),
        mn.group(
            mn.title(DashboardPageState.title, order=3),
            _controls(),
            justify="space-between",
            align="flex-end",
        ),
        _dashboard(),
        sidebar_frame(_copilot()),
        gap="md",
    )
