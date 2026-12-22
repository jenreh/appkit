"""CopilotKit route planner tab.

The chat plans a road trip on an ``mn.map``. The agent's tools change a shared
``TripState`` (stops, road geometry, distance); the page draws it and can edit
it too (remove a stop, reverse), which goes back to the agent. A frontend tool
moves the map, and clearing the route asks for approval in the chat.
"""

import logging
from typing import Any

import reflex as rx
from pydantic import ValidationError
from reflex.event import EventSpec

import appkit_mantine as mn
from appkit_copilotkit import (
    FrontendToolSpec,
    HitlSpec,
    ToolRenderSpec,
    reject_tool_call,
    resolve_tool_call,
    tool_call_expired,
)
from appkit_copilotkit import copilotkit as ck

from app.components.navbar import app_navbar
from app.components.templates import authenticated
from app.copilotkit_route_demo import (
    CONFIRM_CLEAR_ROUTE_TOOL,
    ROUTE_AGENT_ID,
    SHOW_PLACE_TOOL,
)
from app.pages.examples.copilotkit_threads import (
    has_thread,
    run_error_text,
    sidebar_frame,
    thread_id,
)
from app.route_planner import (
    DEFAULT_BOUNDS,
    PlaceSearchError,
    TripState,
    bounds_for,
    describe,
    locate,
    place_bounds,
    unknown_places_message,
    update_route,
)

logger = logging.getLogger(__name__)

MAX_LOG_ENTRIES = 8
MAX_FIT_ZOOM = 10
FIT_PADDING = 56
ROUTE_COLOR = "#228be6"
START_COLOR = "#2f9e44"
END_COLOR = "#e03131"
VIA_COLOR = "#1c7ed6"

SHOW_PLACE = FrontendToolSpec(
    name=SHOW_PLACE_TOOL,
    description="Move the map to any place without changing the route.",
    parameters={
        "type": "object",
        "properties": {"place": {"type": "string"}},
        "required": ["place"],
    },
)

CONFIRM_CLEAR_ROUTE = HitlSpec(
    name=CONFIRM_CLEAR_ROUTE_TOOL,
    description="Ask the user before removing the whole route.",
    parameters={
        "type": "object",
        "properties": {"message": {"type": "string"}},
        "required": ["message"],
    },
    title="Clear the route?",
    message_field="message",
)

TOOL_CARDS = [
    ToolRenderSpec(name="plan_route", title="Plan route", arg_fields=["places"]),
    ToolRenderSpec(name="add_stop", title="Add stop", arg_fields=["place"]),
    ToolRenderSpec(name="remove_stop", title="Remove stop", arg_fields=["place"]),
    ToolRenderSpec(name="reverse_route", title="Reverse route"),
    ToolRenderSpec(name="route_summary", title="Route summary"),
    ToolRenderSpec(name="clear_route", title="Clear route"),
    ToolRenderSpec(name=SHOW_PLACE_TOOL, title="Show place", arg_fields=["place"]),
]

SUGGESTIONS = [
    {"title": "Plan a trip", "message": "Plan a road trip from Hamburg to Munich"},
    {"title": "Stop halfway", "message": "Add a nice town about halfway"},
    {"title": "Add a castle", "message": "Add a castle worth seeing on the way"},
    {"title": "How far?", "message": "How far is it, and how long does it take?"},
    {"title": "Clear route", "message": "Clear the route"},
]


class CopilotKitRouteState(rx.State):
    stops: list[dict[str, Any]] = []
    path: list[list[float]] = []
    distance_km: float = 0.0
    duration_min: float = 0.0
    estimated: bool = False
    bounds: list[list[float]] = DEFAULT_BOUNDS
    routing: bool = False
    run_status: str = "idle"
    tool_log: list[str] = []
    last_error: str = ""

    @rx.var
    def agent_state(self) -> dict[str, Any]:
        return {
            "stops": self.stops,
            "path": self.path,
            "distance_km": self.distance_km,
            "duration_min": self.duration_min,
            "estimated": self.estimated,
        }

    @rx.var
    def summary(self) -> str:
        return describe(self._trip())

    @rx.var
    def has_route(self) -> bool:
        return len(self.path) >= 2  # noqa: PLR2004

    def _trip(self) -> TripState:
        return TripState.model_validate(
            {
                "stops": self.stops,
                "path": self.path,
                "distance_km": self.distance_km,
                "duration_min": self.duration_min,
                "estimated": self.estimated,
            }
        )

    def _apply(self, trip: TripState, *, refit: bool) -> None:
        self.stops = [stop.model_dump() for stop in trip.stops]
        self.path = trip.path
        self.distance_km = trip.distance_km
        self.duration_min = trip.duration_min
        self.estimated = trip.estimated
        if refit and trip.stops:
            points = trip.path or [[stop.lng, stop.lat] for stop in trip.stops]
            self.bounds = bounds_for(points)

    def _log(self, entry: str) -> None:
        if entry not in self.tool_log:
            self.tool_log = [entry, *self.tool_log][:MAX_LOG_ENTRIES]

    @rx.event
    def handle_state_change(self, state: dict[str, Any]) -> None:
        try:
            trip = TripState.model_validate(state)
        except ValidationError:
            logger.warning("Ignoring invalid route state from the agent")
            return
        stops = [stop.model_dump() for stop in trip.stops]
        refit = stops != self.stops or trip.path != self.path
        self._apply(trip, refit=refit)

    @rx.event
    async def remove_stop(self, index: int) -> Any:
        trip = self._trip()
        if not 0 <= index < len(trip.stops):
            return
        del trip.stops[index]
        self.routing = True
        yield
        self._apply(await update_route(trip), refit=True)
        self.routing = False

    @rx.event
    async def reverse_route(self) -> Any:
        trip = self._trip()
        trip.stops.reverse()
        self.routing = True
        yield
        self._apply(await update_route(trip), refit=False)
        self.routing = False

    @rx.event
    async def handle_tool_call(
        self,
        tool_call_id: str,
        name: str,
        args: dict[str, Any],
        deadline_ms: float | None = None,
    ) -> EventSpec | None:
        if tool_call_expired(deadline_ms):
            logger.debug("Skipping expired frontend tool call: %s", name)
            return None
        if name != SHOW_PLACE.name:
            return reject_tool_call(tool_call_id, f"Unknown tool {name}")
        requested = str(args.get("place", ""))
        try:
            place = await locate(requested)
        except PlaceSearchError:
            return reject_tool_call(tool_call_id, "The place search is not reachable")
        if place is None:
            return reject_tool_call(tool_call_id, unknown_places_message([requested]))
        self.bounds = place_bounds(place)
        return resolve_tool_call(tool_call_id, f"The map now shows {place.name}.")

    @rx.event
    def handle_tool_rendered(self, call: dict[str, Any]) -> None:
        if call.get("status") == "complete":
            self._log(f"{call.get('name')}: {call.get('result')}")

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
        self.last_error = run_error_text(info)

    @rx.event
    def handle_error(self, error: dict[str, Any]) -> None:
        self.last_error = f"{error.get('code')}: {error.get('message')}"


def _stop_color(index: rx.Var) -> rx.Var:
    last = CopilotKitRouteState.stops.length() - 1
    return rx.cond(
        index == 0, START_COLOR, rx.cond(index == last, END_COLOR, VIA_COLOR)
    )


def _marker(stop: rx.Var, index: rx.Var) -> rx.Component:
    return mn.map.marker(
        mn.marker.content(
            rx.box(
                width="16px",
                height="16px",
                border_radius="50%",
                border="2px solid white",
                background=_stop_color(index),
                box_shadow="0 1px 3px rgba(0, 0, 0, 0.3)",
            ),
            mn.marker.label(stop["name"].to(str), position="top"),
        ),
        longitude=stop["lng"].to(float),
        latitude=stop["lat"].to(float),
    )


def _map() -> rx.Component:
    return rx.box(
        mn.map(
            mn.map.controls(show_zoom=True, show_fullscreen=True),
            rx.cond(
                CopilotKitRouteState.has_route,
                mn.map.route(
                    id="copilot-route",
                    coordinates=CopilotKitRouteState.path,
                    color=ROUTE_COLOR,
                    width=5,
                    opacity=0.85,
                ),
            ),
            rx.foreach(CopilotKitRouteState.stops, _marker),
            bounds=CopilotKitRouteState.bounds,
            bounds_padding=FIT_PADDING,
            bounds_max_zoom=MAX_FIT_ZOOM,
            loading=CopilotKitRouteState.routing,
        ),
        height="560px",
        w="100%",
        style={"borderRadius": "8px", "overflow": "hidden", "position": "relative"},
    )


def _stop_item(stop: rx.Var, index: rx.Var) -> rx.Component:
    return mn.timeline.item(
        mn.group(
            mn.text(stop["name"].to(str), fw=500),
            mn.action_icon(
                rx.icon("x", size=14),
                variant="subtle",
                color="gray",
                size="sm",
                aria_label="Remove stop",
                on_click=CopilotKitRouteState.remove_stop(index),
            ),
            justify="space-between",
        ),
        bullet=rx.icon("map-pin", size=12),
        color=_stop_color(index),
    )


def _trip_card() -> rx.Component:
    return mn.paper(
        mn.stack(
            mn.group(
                mn.text("Trip (shared state)", fw=600),
                rx.cond(
                    CopilotKitRouteState.estimated,
                    mn.badge("estimate", color="orange", variant="light"),
                ),
                justify="space-between",
            ),
            rx.cond(
                CopilotKitRouteState.stops.length() > 0,
                mn.timeline(
                    rx.foreach(CopilotKitRouteState.stops, _stop_item),
                    active=CopilotKitRouteState.stops.length() - 1,
                    bullet_size=22,
                    line_width=2,
                ),
                mn.text(
                    "No route yet. Ask for a trip to any place.",
                    c="dimmed",
                    size="sm",
                ),
            ),
            mn.text(CopilotKitRouteState.summary, size="sm"),
            mn.button(
                "Reverse",
                left_section=rx.icon("arrow-up-down", size=14),
                variant="light",
                disabled=CopilotKitRouteState.stops.length() < 2,  # noqa: PLR2004
                loading=CopilotKitRouteState.routing,
                on_click=CopilotKitRouteState.reverse_route,
            ),
        ),
        with_border=True,
        p="md",
    )


def _status_card() -> rx.Component:
    return mn.paper(
        mn.stack(
            mn.group(
                mn.text("Run status:"),
                mn.badge(CopilotKitRouteState.run_status, variant="outline"),
            ),
            mn.text("Completed tool calls", fw=600, size="sm"),
            rx.foreach(
                CopilotKitRouteState.tool_log,
                lambda entry: mn.text(entry, size="xs", c="dimmed", line_clamp=2),
            ),
            rx.cond(
                CopilotKitRouteState.last_error != "",
                mn.alert(
                    CopilotKitRouteState.last_error,
                    color="red",
                    title="CopilotKit error",
                ),
            ),
        ),
        with_border=True,
        p="md",
    )


def _copilot() -> rx.Component:
    return ck(
        ck.frontend_tools(
            [SHOW_PLACE], on_tool_call=CopilotKitRouteState.handle_tool_call
        ),
        ck.agent_state_sync(
            agent_id=ROUTE_AGENT_ID,
            state=CopilotKitRouteState.agent_state,
            on_state_change=CopilotKitRouteState.handle_state_change,
        ),
        ck.run_events(
            agent_id=ROUTE_AGENT_ID,
            on_run_started=CopilotKitRouteState.handle_run_started,
            on_run_finished=CopilotKitRouteState.handle_run_finished,
            on_run_error=CopilotKitRouteState.handle_run_error,
        ),
        ck.chat_suggestions(suggestions=SUGGESTIONS, agent_id=ROUTE_AGENT_ID),
        ck.tool_renderers(
            TOOL_CARDS, on_tool_call_rendered=CopilotKitRouteState.handle_tool_rendered
        ),
        ck.human_in_the_loop(
            [CONFIRM_CLEAR_ROUTE],
            on_tool_call_rendered=CopilotKitRouteState.handle_tool_rendered,
        ),
        ck.default_tool_renderer(),
        rx.cond(
            has_thread(),
            ck.sidebar(
                agent_id=ROUTE_AGENT_ID,
                thread_id=thread_id(ROUTE_AGENT_ID),
                is_modal_default_open=True,
                labels={"modalHeaderTitle": "Route planner"},
            ),
        ),
        agent_id=ROUTE_AGENT_ID,
        on_error=CopilotKitRouteState.handle_error,
    )


def route_tab() -> rx.Component:
    """Map, trip card and chat of the route planner tab."""
    return mn.stack(
        mn.text(
            "Plan a road trip in the chat, in your own words and to any place: "
            "'three days from Hamburg to Lake Garda with short drives', 'add a "
            "castle on the way', 'skip Leipzig', 'drive it the other way round'. "
            "You can also remove stops or reverse the trip here.",
            c="dimmed",
        ),
        mn.grid(
            mn.grid_col(_map(), span={"base": 12, "lg": 8}),
            mn.grid_col(
                mn.stack(_trip_card(), _status_card(), gap="md"),
                span={"base": 12, "lg": 4},
            ),
        ),
        sidebar_frame(_copilot()),
        gap="md",
    )


@authenticated(
    route="/examples/copilotkit-route",
    title="CopilotKit Routes",
    navbar=app_navbar(),
    with_header=False,
    on_load=CopilotKitRouteState.reset_run_status,
)
def copilotkit_route_examples() -> rx.Component:
    return mn.container(
        mn.stack(
            mn.title("CopilotKit Routes", order=2),
            route_tab(),
            gap="md",
        ),
        size="lg",
        w="100%",
        py="md",
    )
