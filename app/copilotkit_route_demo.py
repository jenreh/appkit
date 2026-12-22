"""Route planner agent for the CopilotKit map example.

The tools work on a shared ``TripState``: they find places, fetch a road route
and send the new state to the page, which draws it on the map. The page adds
the frontend tool ``show_place`` and the approval ``confirm_clear_route``.
"""

import logging

from pydantic_ai import Agent, RunContext, ToolReturn
from pydantic_ai.ui import StateDeps

from appkit_copilotkit.backend.runtime import (
    AgentRegistration,
    AgentRegistry,
    state_deps_factory,
    with_state_snapshot,
)

from app.copilotkit_model import example_run
from app.route_planner import (
    PlaceSearchError,
    TripState,
    describe,
    locate,
    resolve_places,
    stop_on_route,
    unknown_places_message,
    update_route,
)

logger = logging.getLogger(__name__)

ROUTE_AGENT_ID = "route_planner"
SHOW_PLACE_TOOL = "show_place"
CONFIRM_CLEAR_ROUTE_TOOL = "confirm_clear_route"
INSTRUCTIONS = f"""\
You plan road trips by car on a map the user sees next to the chat.
Answer in the language of the
user's latest message, in at most three sentences.
- Places can be anywhere: cities, villages, sights, addresses. When a name is
  ambiguous, add the region or country, for example "Freiburg, Germany".
- When the user asks for an idea ("a nice stop halfway", "a castle on the way"),
  pick a real place that fits the route yourself and add it. Say in one
  sentence why.
- For a new trip, another order, or several changes at once, call plan_route
  with the complete list of stops. For one more stop call add_stop and choose
  the position that makes the smallest detour.
- To only look at a place without changing the route, call {SHOW_PLACE_TOOL}.
- Take distances and driving times only from tool results or the current
  route below. Never estimate them.
- Before you call clear_route, always call {CONFIRM_CLEAR_ROUTE_TOOL}. Clear the
  route only when its result is "approved"; otherwise say that you kept it."""

SEARCH_DOWN = "The place search does not answer right now. The route is unchanged."
MIN_STOPS = 2


route_agent: Agent[StateDeps[TripState], str] = Agent(
    deps_type=StateDeps[TripState],
    name=ROUTE_AGENT_ID,
    instructions=INSTRUCTIONS,
)


@route_agent.instructions
def current_route(ctx: RunContext[StateDeps[TripState]]) -> str:
    """The route as it is now, including what the user changed on the page."""
    return f"Current route: {describe(ctx.deps.state)}"


async def _changed(trip: TripState) -> ToolReturn:
    await update_route(trip)
    return with_state_snapshot(describe(trip), trip)


@route_agent.tool(sequential=True)
async def plan_route(
    ctx: RunContext[StateDeps[TripState]], places: list[str]
) -> ToolReturn | str:
    """Replace the route with the given places, in travel order."""
    trip = ctx.deps.state
    try:
        stops, unknown = await resolve_places(places, trip.stops)
    except PlaceSearchError:
        return SEARCH_DOWN
    if unknown:
        return unknown_places_message(unknown)
    if len(stops) < MIN_STOPS:
        return "A route needs a start and a destination."
    trip.stops = stops
    return await _changed(trip)


@route_agent.tool(sequential=True)
async def add_stop(
    ctx: RunContext[StateDeps[TripState]], place: str, position: int | None = None
) -> ToolReturn | str:
    """Add a stop. ``position`` is 1-based; default: before the destination."""
    try:
        found = await locate(place)
    except PlaceSearchError:
        return SEARCH_DOWN
    if found is None:
        return unknown_places_message([place])
    stops = ctx.deps.state.stops
    if stop_on_route(stops, found.name) is not None:
        return f"{found.name} is already on the route."
    default = len(stops) - 1 if len(stops) >= MIN_STOPS else len(stops)
    index = default if position is None else max(0, min(position - 1, len(stops)))
    stops.insert(index, found)
    return await _changed(ctx.deps.state)


@route_agent.tool(sequential=True)
async def remove_stop(
    ctx: RunContext[StateDeps[TripState]], place: str
) -> ToolReturn | str:
    """Remove a stop, given its name in the current route."""
    trip = ctx.deps.state
    found = stop_on_route(trip.stops, place)
    if found is None:
        return f"{place} is not on the route."
    trip.stops = [stop for stop in trip.stops if stop.name != found.name]
    return await _changed(trip)


@route_agent.tool(sequential=True)
async def reverse_route(ctx: RunContext[StateDeps[TripState]]) -> ToolReturn | str:
    """Drive the route the other way round."""
    trip = ctx.deps.state
    if len(trip.stops) < MIN_STOPS:
        return "There is no route to reverse."
    trip.stops = list(reversed(trip.stops))
    return await _changed(trip)


@route_agent.tool
def route_summary(ctx: RunContext[StateDeps[TripState]]) -> str:
    """Stops, distance and driving time of the current route."""
    return describe(ctx.deps.state)


@route_agent.tool(sequential=True)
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
            description="Plans road trips on a map",
            display_name="Route planner",
            prepare_run=example_run(state_deps_factory(TripState)),
        )
    )
