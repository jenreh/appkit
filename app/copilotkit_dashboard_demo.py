"""Dashboard agent for the CopilotKit dashboard example.

A scripted ``FunctionModel`` (no API key needed) turns chat prompts into tool
calls. The tools build a complete sales dashboard (KPIs, monthly chart,
product split, region ranking) and send it to the page as shared state; the
page renders it with Mantine charts.

Prompts (English or German):

- "sales dashboard for Europe 2025" / "umsatz asien": ``build_dashboard``
  (region and year are optional and keep their current values)
- "bar chart" / "liniendiagramm": ``set_chart_type``
- "chart of products" / "diagramm umsatz nach region" / "kpi card":
  ``show_card``, which answers in the chat with a card of ``mn.*``
  components (see ``app.sales_cards``) instead of changing the page
- "summarize" / "zusammenfassung": ``summarize_dashboard``
- "clear" / "löschen": ``clear_dashboard``
"""

import logging
import re
from collections.abc import AsyncIterator

from pydantic_ai import Agent, RunContext, ToolReturn
from pydantic_ai.messages import ModelMessage, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel
from pydantic_ai.ui import StateDeps

from appkit_copilotkit import card_payload, is_card
from appkit_copilotkit.backend.runtime import (
    AgentRegistration,
    AgentRegistry,
    state_deps_factory,
    with_state_snapshot,
)

from app.copilotkit_demo import last_request, stream_words, tool_call, user_text
from app.sales_cards import CardKind, CardTopic, card_summary, sales_card
from app.sales_dashboard import (
    ALL_REGIONS,
    DEFAULT_YEAR,
    ChartType,
    DashboardState,
    describe,
    find_region,
    region_in_text,
    unknown_region_message,
    year_error,
)
from app.sales_dashboard import (
    build_dashboard as build,
)

logger = logging.getLogger(__name__)

DASHBOARD_AGENT_ID = "sales_dashboard"
HELP_TEXT = (
    "I build sales dashboards. Try 'sales dashboard', 'dashboard for Europe "
    "2025', 'now Asia', 'bar chart', 'chart of products', 'kpi card', "
    "'summarize' or 'clear'."
)
CARD_TOOL = "show_card"

_CLEAR = re.compile(r"\b(?:clear|reset|löschen|loeschen|leeren)\b")
_SUMMARY = re.compile(r"summar|highlight|insight|zusammenfass|überblick")
_CHART = (
    (re.compile(r"\bbar\b|balken|säulen"), "bar"),
    (re.compile(r"\bline\b|linie"), "line"),
    (re.compile(r"\barea\b|fläche"), "area"),
)
_ROUND_CHART: tuple[tuple[re.Pattern[str], CardKind], ...] = (
    (re.compile(r"\bpie\b|kuchen|torte"), "pie"),
    (re.compile(r"donut|\bring"), "donut"),
)
_CARD_WORD = re.compile(
    r"chart|diagram|graph|plot|grafik|schaubild|\bpie\b|donut|\bcard|karte|kachel"
)
_TOPICS: tuple[tuple[re.Pattern[str], CardTopic], ...] = (
    (re.compile(r"kpi|kennzahl|key figure"), "kpis"),
    (re.compile(r"product|produkt"), "products"),
    (re.compile(r"region|market|markt|länder"), "regions"),
    (re.compile(r"month|monat|trend|verlauf|revenue|umsatz"), "monthly"),
)
_DASHBOARD = re.compile(r"dashboard|sales|revenue|umsatz|verkauf|report|bericht|kpi")
_YEAR = re.compile(r"\b(20\d\d)\b")


def _region_and_year(text: str) -> dict[str, object]:
    args: dict[str, object] = {}
    if region := region_in_text(text):
        args["region"] = region
    if year := _YEAR.search(text):
        args["year"] = int(year.group(1))
    return args


def _card_call(text: str) -> dict[int, DeltaToolCall] | None:
    """A card in the chat (``show_card``) or a new page chart type."""
    if not _CARD_WORD.search(text):
        return None
    kind = next((kind for pattern, kind in _CHART if pattern.search(text)), None)
    topic = next((topic for pattern, topic in _TOPICS if pattern.search(text)), None)
    if topic is None and kind is not None:
        return tool_call("set_chart_type", chart_type=kind)
    if round_kind := next((k for p, k in _ROUND_CHART if p.search(text)), None):
        kind, topic = round_kind, topic or "products"
    args = {"topic": topic or "monthly", **_region_and_year(text)}
    if kind:
        args["kind"] = kind
    return tool_call(CARD_TOOL, **args)


def tool_for_prompt(text: str) -> dict[int, DeltaToolCall] | None:
    """Scripted tool call for a lower-cased prompt, if any."""
    if _CLEAR.search(text):
        return tool_call("clear_dashboard")
    if call := _card_call(text):
        return call
    if _SUMMARY.search(text):
        return tool_call("summarize_dashboard")
    args = _region_and_year(text)
    if args or _DASHBOARD.search(text):
        return tool_call("build_dashboard", **args)
    return None


def reply_after_tool(part: ToolReturnPart) -> str:
    """Chat text after a tool result; a card is drawn by its renderer."""
    if is_card(part.content):
        return f"Here is the card: {part.content['summary']}."
    return part.model_response_str()


async def scripted_dashboard_stream(
    messages: list[ModelMessage], _info: AgentInfo
) -> AsyncIterator[str | dict[int, DeltaToolCall]]:
    request = last_request(messages)
    if request is None:
        yield HELP_TEXT
        return
    returns = [p for p in request.parts if isinstance(p, ToolReturnPart)]
    if returns:
        reply = reply_after_tool(returns[-1])
    else:
        call = tool_for_prompt(user_text(request).strip().lower())
        if call is not None:
            yield call
            return
        reply = HELP_TEXT
    async for chunk in stream_words(reply, 0.02):
        yield chunk


dashboard_agent: Agent[StateDeps[DashboardState], str] = Agent(
    FunctionModel(stream_function=scripted_dashboard_stream),
    deps_type=StateDeps[DashboardState],
    name=DASHBOARD_AGENT_ID,
)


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


@dashboard_agent.tool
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


@dashboard_agent.tool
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


@dashboard_agent.tool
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
            description="Scripted sales dashboard builder (no LLM)",
            display_name="Sales dashboard",
            deps_factory=state_deps_factory(DashboardState),
        )
    )
