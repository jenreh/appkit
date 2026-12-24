"""Tab of the route planner demo: map, trip card and chat.

The agent's tools change a shared ``TripState`` (stops, road geometry,
distance); the page draws it and can edit it too (remove a stop, reverse),
which goes back to the agent. A frontend tool moves the map, and clearing the
route asks for approval in the chat.
"""

import reflex as rx

import appkit_mantine as mn
from appkit_copilotkit import HitlSpec, ToolRenderSpec
from appkit_copilotkit import copilotkit as ck
from appkit_copilotkit_demo.route_planner.agent import (
    CONFIRM_CLEAR_ROUTE_TOOL,
    ROUTE_AGENT_ID,
    SHOW_PLACE_TOOL,
)
from appkit_copilotkit_demo.route_planner.state import SHOW_PLACE, RoutePageState
from appkit_copilotkit_demo.shared.chat import chat_sidebar, sidebar_frame
from appkit_copilotkit_demo.shared.run_status import run_status_row, tool_call_log

MAX_FIT_ZOOM = 10
FIT_PADDING = 56
ROUTE_COLOR = "#228be6"
START_COLOR = "#2f9e44"
END_COLOR = "#e03131"
VIA_COLOR = "#1c7ed6"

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


def _stop_color(index: rx.Var) -> rx.Var:
    last = RoutePageState.stops.length() - 1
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
                RoutePageState.has_route,
                mn.map.route(
                    id="copilot-route",
                    coordinates=RoutePageState.path,
                    color=ROUTE_COLOR,
                    width=5,
                    opacity=0.85,
                ),
            ),
            rx.foreach(RoutePageState.stops, _marker),
            bounds=RoutePageState.bounds,
            bounds_padding=FIT_PADDING,
            bounds_max_zoom=MAX_FIT_ZOOM,
            loading=RoutePageState.routing,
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
                on_click=RoutePageState.remove_stop(index),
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
                    RoutePageState.estimated,
                    mn.badge("estimate", color="orange", variant="light"),
                ),
                justify="space-between",
            ),
            rx.cond(
                RoutePageState.stops.length() > 0,
                mn.timeline(
                    rx.foreach(RoutePageState.stops, _stop_item),
                    active=RoutePageState.stops.length() - 1,
                    bullet_size=22,
                    line_width=2,
                ),
                mn.text(
                    "No route yet. Ask for a trip to any place.",
                    c="dimmed",
                    size="sm",
                ),
            ),
            mn.text(RoutePageState.summary, size="sm"),
            mn.button(
                "Reverse",
                left_section=rx.icon("arrow-up-down", size=14),
                variant="light",
                disabled=RoutePageState.stops.length() < 2,  # noqa: PLR2004
                loading=RoutePageState.routing,
                on_click=RoutePageState.reverse_route,
            ),
        ),
        with_border=True,
        p="md",
    )


def _status_card() -> rx.Component:
    return mn.paper(
        mn.stack(
            run_status_row(RoutePageState),
            tool_call_log(RoutePageState, line_clamp=2),
        ),
        with_border=True,
        p="md",
    )


def _copilot() -> rx.Component:
    return ck(
        ck.frontend_tools([SHOW_PLACE], on_tool_call=RoutePageState.handle_tool_call),
        ck.agent_state_sync(
            agent_id=ROUTE_AGENT_ID,
            state=RoutePageState.agent_state,
            on_state_change=RoutePageState.handle_state_change,
        ),
        ck.run_events(
            agent_id=ROUTE_AGENT_ID,
            on_run_started=RoutePageState.handle_run_started,
            on_run_finished=RoutePageState.handle_run_finished,
            on_run_error=RoutePageState.handle_run_error,
        ),
        ck.chat_suggestions(suggestions=SUGGESTIONS, agent_id=ROUTE_AGENT_ID),
        ck.tool_renderers(
            TOOL_CARDS, on_tool_call_rendered=RoutePageState.handle_tool_rendered
        ),
        ck.human_in_the_loop(
            [CONFIRM_CLEAR_ROUTE],
            on_tool_call_rendered=RoutePageState.handle_tool_rendered,
        ),
        ck.default_tool_renderer(),
        chat_sidebar(ROUTE_AGENT_ID, "Route planner"),
        agent_id=ROUTE_AGENT_ID,
        on_error=RoutePageState.handle_error,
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
