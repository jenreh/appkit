"""Dashboard agent for the CopilotKit dashboard example.

``build_dashboard`` and ``set_chart_type`` change the dashboard on the page
through shared state. In the chat the agent answers with cards: ``show_card``
draws the usual ones (see ``app.sales_cards``), and for every other question
the agent reads ``sales_figures`` and designs a card with ``render_ui``.
"""

import logging
from typing import Any

from pydantic_ai import Agent, RunContext, ToolReturn
from pydantic_ai.ui import StateDeps

from appkit_copilotkit import card_payload
from appkit_copilotkit.backend.runtime import (
    AgentRegistration,
    AgentRegistry,
    state_deps_factory,
    with_state_snapshot,
)
from appkit_copilotkit.ui_tools import GENERATIVE_UI_TOOL, generative_ui_toolset

from app.copilotkit_model import example_run
from app.sales_cards import CardKind, CardTopic, card_summary, sales_card
from app.sales_dashboard import (
    ALL_REGIONS,
    DEFAULT_YEAR,
    FIRST_YEAR,
    LAST_YEAR,
    REGION_NAMES,
    ChartType,
    DashboardState,
    describe,
    find_region,
    unknown_region_message,
    year_error,
)
from app.sales_dashboard import (
    build_dashboard as build,
)

logger = logging.getLogger(__name__)

DASHBOARD_AGENT_ID = "sales_dashboard"
CARD_TOOL = "show_card"
INSTRUCTIONS = f"""\
You are a sales analyst. The user sees a sales dashboard next to the chat.
Answer in the language of the
user's latest message, briefly.
- The data covers the regions {", ".join(REGION_NAMES)} and the years
  {FIRST_YEAR} to {LAST_YEAR}. Revenue is in thousand euros (k€).
- "Show", "open" or "switch" the dashboard: build_dashboard. Another chart type
  on the page: set_chart_type.
- One chart or card in the chat about a single region and year: {CARD_TOOL}.
- Anything else, such as comparing regions or years: read the numbers with
  sales_figures (one call per region and year), then answer in words or design
  a card with {GENERATIVE_UI_TOOL}.
- Take every number from a tool result or the current dashboard. Never invent
  or guess one."""


dashboard_agent: Agent[StateDeps[DashboardState], str] = Agent(
    deps_type=StateDeps[DashboardState],
    name=DASHBOARD_AGENT_ID,
    instructions=INSTRUCTIONS,
    toolsets=[generative_ui_toolset()],
)


@dashboard_agent.instructions
def current_dashboard(ctx: RunContext[StateDeps[DashboardState]]) -> str:
    """The dashboard as it is now, including what the user changed on the page."""
    dashboard = ctx.deps.state
    return f"Current dashboard ({dashboard.chart_type} chart): {describe(dashboard)}"


def _build_for(
    current: DashboardState, region: str | None, year: int | None
) -> DashboardState | str:
    """Dashboard for a region and year, defaulting to the current ones.

    Returns the error message for an unknown region or year instead.
    """
    name = region or current.region or ALL_REGIONS
    canonical = find_region(name)
    if canonical is None:
        return unknown_region_message(name)
    chosen_year = year or current.year or DEFAULT_YEAR
    if error := year_error(chosen_year):
        return error
    return build(canonical, chosen_year, current.chart_type)


@dashboard_agent.tool(sequential=True)
def build_dashboard(
    ctx: RunContext[StateDeps[DashboardState]],
    region: str | None = None,
    year: int | None = None,
) -> ToolReturn | str:
    """Build the sales dashboard for a region and year and show it on the page.

    Omitted values keep the current dashboard's region and year.
    """
    built = _build_for(ctx.deps.state, region, year)
    if isinstance(built, str):
        return built
    ctx.deps.state = built
    return with_state_snapshot(describe(ctx.deps.state), ctx.deps.state)


@dashboard_agent.tool_plain
def sales_figures(region: str, year: int) -> dict[str, Any] | str:
    """Read the numbers of one region and year; changes nothing.

    Returns KPIs, revenue per month (with the previous year), per product and
    per region.
    """
    built = _build_for(DashboardState(), region, year)
    if isinstance(built, str):
        return built
    return built.model_dump(mode="json", exclude={"chart_type"})


@dashboard_agent.tool(sequential=True)
def set_chart_type(
    ctx: RunContext[StateDeps[DashboardState]], chart_type: ChartType
) -> ToolReturn | str:
    """Draw the monthly revenue as an area, bar or line chart."""
    dashboard = ctx.deps.state
    if not dashboard.kpis:
        return "There is no dashboard yet. Ask for a sales dashboard first."
    dashboard.chart_type = chart_type
    return with_state_snapshot(f"The chart is now a {chart_type} chart.", dashboard)


@dashboard_agent.tool
def summarize_dashboard(ctx: RunContext[StateDeps[DashboardState]]) -> str:
    """Key numbers of the dashboard the page shows."""
    return describe(ctx.deps.state)


@dashboard_agent.tool(sequential=True)
def clear_dashboard(ctx: RunContext[StateDeps[DashboardState]]) -> ToolReturn:
    """Remove the dashboard from the page."""
    ctx.deps.state = DashboardState(chart_type=ctx.deps.state.chart_type)
    return with_state_snapshot("The dashboard is cleared.", ctx.deps.state)


@dashboard_agent.tool
def show_card(
    ctx: RunContext[StateDeps[DashboardState]],
    topic: CardTopic = "monthly",
    kind: CardKind | None = None,
    region: str | None = None,
    year: int | None = None,
) -> dict[str, object] | str:
    """Answer in the chat with a card; the page's dashboard is not changed.

    ``topic`` is the monthly revenue, the product split, the region ranking
    or the key figures; ``kind`` picks the chart. Omitted region and year
    come from the page's dashboard.
    """
    built = _build_for(ctx.deps.state, region, year)
    if isinstance(built, str):
        return built
    return card_payload(
        sales_card(built, topic, kind), summary=card_summary(built, topic)
    )


def register_dashboard_agent(registry: AgentRegistry) -> None:
    registry.register(
        AgentRegistration(
            agent_id=DASHBOARD_AGENT_ID,
            agent=dashboard_agent,
            description="Builds sales dashboards and answers questions about them",
            display_name="Sales dashboard",
            prepare_run=example_run(state_deps_factory(DashboardState)),
        )
    )
