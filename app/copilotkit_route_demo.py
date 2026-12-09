"""Route planner agent for the CopilotKit map example.

A scripted ``FunctionModel`` (no API key needed) turns chat prompts into tool
calls on a shared ``TripState``. The tools resolve places, fetch a road route
and send the new state to the page, which draws it on the map.

Prompts (English or German):

- "route from Hamburg via Hannover to Munich" / "von Kiel nach Prag":
  ``plan_route``
- "add a stop in Leipzig" / "zwischenstopp in Leipzig": ``add_stop``
- "remove Leipzig" / "entferne Leipzig": ``remove_stop``
- "reverse" / "umdrehen": ``reverse_route``
- "how far is it" / "wie weit": ``route_summary``
- "which places" / "orte": ``list_places``
- "show Vienna" / "zeige Wien": frontend tool ``show_place`` (Reflex state)
- "clear the route" / "löschen": human-in-the-loop ``confirm_clear_route``,
  then ``clear_route`` when approved
"""

import logging
import re
from collections.abc import AsyncIterator

from pydantic_ai import Agent, RunContext, ToolReturn
from pydantic_ai.messages import ModelMessage, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel
from pydantic_ai.ui import StateDeps

from appkit_copilotkit.backend.runtime import (
    AgentRegistration,
    AgentRegistry,
    state_deps_factory,
    with_state_snapshot,
)

from app.copilotkit_demo import (
    APPROVED,
    last_request,
    stream_words,
    tool_call,
    user_text,
)
from app.route_planner import (
    PLACE_NAMES,
    TripState,
    describe,
    find_place,
    resolve_places,
    unknown_places_message,
    update_route,
)

logger = logging.getLogger(__name__)

ROUTE_AGENT_ID = "route_planner"
SHOW_PLACE_TOOL = "show_place"
CONFIRM_CLEAR_ROUTE_TOOL = "confirm_clear_route"
HELP_TEXT = (
    "I plan road trips on the map. Try 'route from Hamburg to Munich', "
    "'add a stop in Leipzig', 'remove Leipzig', 'reverse', 'how far is it', "
    "'show Vienna', 'which places' or 'clear the route'."
)

_SPLIT = re.compile(r"\s*(?:,|\band\b|\bund\b)\s*")
_TRAILER = re.compile(r"\s+(?:by|mit|per|please|bitte)\b.*$")
_ROUTE = (
    re.compile(r"from\s+(.+?)(?:\s+via\s+(.+?))?\s+to\s+(.+)"),
    re.compile(r"von\s+(.+?)(?:\s+über\s+(.+?))?\s+nach\s+(.+)"),
)
_CLEAR = re.compile(r"\b(?:clear|reset|löschen|loeschen)\b")
_REVERSE = re.compile(r"\b(?:reverse|umdrehen|rückweg|way back)\b")
_REMOVE = re.compile(
    r"(?:remove|delete|drop|entferne|lösche|ohne)\s+(?:the\s+)?(?:stop\s+)?"
    r"(?:in\s+|at\s+)?(.+)"
)
_ADD = (
    re.compile(
        r"(?:add|füge)(?:\s+a)?(?:\s+stop)?(?:\s+(?:in|at|bei))?\s+(.+?)"
        r"(?:\s+hinzu)?$"
    ),
    re.compile(r"(?:zwischenstopp|zwischenhalt|halt|stop)\s+(?:in|at|bei)\s+(.+)"),
)
_SHOW = re.compile(r"(?:show|zoom to|fly to|zeige|zeig)\s+(?:me\s+|mir\s+)?(.+)")
_SUMMARY = re.compile(r"how far|how long|distance|wie weit|wie lange|summary")
_PLACES = re.compile(r"\b(?:places|cities|orte|städte)\b")
_PLACE_RULES = (
    (_REMOVE, "remove_stop"),
    *((pattern, "add_stop") for pattern in _ADD),
    (_SHOW, SHOW_PLACE_TOOL),
)
_QUESTION_RULES = ((_SUMMARY, "route_summary"), (_PLACES, "list_places"))


def _place_arg(text: str) -> str:
    return _TRAILER.sub("", text).strip(" .?!")


def _route_places(text: str) -> list[str] | None:
    for pattern in _ROUTE:
        if match := pattern.search(text):
            start, via, end = match.groups()
            stops = [start, *(_SPLIT.split(via) if via else []), end]
            return [_place_arg(stop) for stop in stops if stop.strip()]
    return None


def tool_for_prompt(text: str) -> dict[int, DeltaToolCall] | None:
    """Scripted tool call for a lower-cased prompt, if any."""
    if _CLEAR.search(text):
        return tool_call(CONFIRM_CLEAR_ROUTE_TOOL, message="Remove the whole route?")
    if _REVERSE.search(text):
        return tool_call("reverse_route")
    if places := _route_places(text):
        return tool_call("plan_route", places=places)
    for pattern, name in _PLACE_RULES:
        if match := pattern.match(text):
            return tool_call(name, place=_place_arg(match.group(1)))
    name = next((name for pattern, name in _QUESTION_RULES if pattern.search(text)), "")
    return tool_call(name) if name else None


def after_tool(part: ToolReturnPart) -> dict[int, DeltaToolCall] | str:
    """Scripted reaction to a tool result: a follow-up call or a reply."""
    content = part.model_response_str()
    if part.tool_name == CONFIRM_CLEAR_ROUTE_TOOL:
        if APPROVED in content:
            return tool_call("clear_route")
        return "Okay, I kept the route."
    return content


async def scripted_route_stream(
    messages: list[ModelMessage], _info: AgentInfo
) -> AsyncIterator[str | dict[int, DeltaToolCall]]:
    request = last_request(messages)
    if request is None:
        yield HELP_TEXT
        return
    returns = [p for p in request.parts if isinstance(p, ToolReturnPart)]
    reply: dict[int, DeltaToolCall] | str | None
    if returns:
        reply = after_tool(returns[-1])
    else:
        reply = tool_for_prompt(user_text(request).strip().lower()) or HELP_TEXT
    if isinstance(reply, dict):
        yield reply
        return
    async for chunk in stream_words(reply, 0.02):
        yield chunk


route_agent: Agent[StateDeps[TripState], str] = Agent(
    FunctionModel(stream_function=scripted_route_stream),
    deps_type=StateDeps[TripState],
    name=ROUTE_AGENT_ID,
)


async def _changed(trip: TripState) -> ToolReturn:
    await update_route(trip)
    return with_state_snapshot(describe(trip), trip)


@route_agent.tool
async def plan_route(
    ctx: RunContext[StateDeps[TripState]], places: list[str]
) -> ToolReturn | str:
    """Replace the route with the given places, in travel order."""
    stops, unknown = resolve_places(places)
    if unknown:
        return unknown_places_message(unknown)
    if len(stops) < 2:  # noqa: PLR2004
        return "A route needs a start and a destination."
    ctx.deps.state.stops = stops
    return await _changed(ctx.deps.state)


@route_agent.tool
async def add_stop(
    ctx: RunContext[StateDeps[TripState]], place: str, position: int | None = None
) -> ToolReturn | str:
    """Add a stop. ``position`` is 1-based; default: before the destination."""
    found = find_place(place)
    if found is None:
        return unknown_places_message([place])
    stops = ctx.deps.state.stops
    if any(stop.name == found.name for stop in stops):
        return f"{found.name} is already on the route."
    default = len(stops) - 1 if len(stops) >= 2 else len(stops)  # noqa: PLR2004
    index = default if position is None else max(0, min(position - 1, len(stops)))
    stops.insert(index, found)
    return await _changed(ctx.deps.state)


@route_agent.tool
async def remove_stop(
    ctx: RunContext[StateDeps[TripState]], place: str
) -> ToolReturn | str:
    """Remove a stop from the route."""
    found = find_place(place)
    trip = ctx.deps.state
    if found is None or all(stop.name != found.name for stop in trip.stops):
        return f"{place} is not on the route."
    trip.stops = [stop for stop in trip.stops if stop.name != found.name]
    return await _changed(trip)


@route_agent.tool
async def reverse_route(ctx: RunContext[StateDeps[TripState]]) -> ToolReturn | str:
    """Drive the route the other way round."""
    trip = ctx.deps.state
    if len(trip.stops) < 2:  # noqa: PLR2004
        return "There is no route to reverse."
    trip.stops = list(reversed(trip.stops))
    return await _changed(trip)


@route_agent.tool
def route_summary(ctx: RunContext[StateDeps[TripState]]) -> str:
    """Stops, distance and driving time of the current route."""
    return describe(ctx.deps.state)


@route_agent.tool_plain
def list_places() -> str:
    """Places the planner knows."""
    return f"I know these places: {', '.join(PLACE_NAMES)}."


@route_agent.tool
async def clear_route(ctx: RunContext[StateDeps[TripState]]) -> ToolReturn:
    """Remove every stop. Only call after the user approved it."""
    trip = ctx.deps.state
    trip.stops = []
    await update_route(trip)
    return with_state_snapshot("The route is cleared.", trip)


def register_route_agent(registry: AgentRegistry) -> None:
    registry.register(
        AgentRegistration(
            agent_id=ROUTE_AGENT_ID,
            agent=route_agent,
            description="Scripted route planner (no LLM)",
            display_name="Route planner",
            deps_factory=state_deps_factory(TripState),
        )
    )
