"""Page state of the route planner demo."""

import logging
from typing import Any

import reflex as rx
from pydantic import ValidationError
from reflex.event import EventSpec

from appkit_copilotkit import (
    FrontendToolSpec,
    reject_tool_call,
    resolve_tool_call,
    tool_call_expired,
)
from appkit_copilotkit_demo.route_planner.agent import SHOW_PLACE_TOOL
from appkit_copilotkit_demo.route_planner.places import (
    PlaceSearchError,
    locate,
    unknown_places_message,
)
from appkit_copilotkit_demo.route_planner.routing import update_route
from appkit_copilotkit_demo.route_planner.trip import (
    DEFAULT_BOUNDS,
    TripState,
    bounds_for,
    describe,
    place_bounds,
)
from appkit_copilotkit_demo.shared.run_status import RunStatusMixin

logger = logging.getLogger(__name__)

SHOW_PLACE = FrontendToolSpec(
    name=SHOW_PLACE_TOOL,
    description="Move the map to any place without changing the route.",
    parameters={
        "type": "object",
        "properties": {"place": {"type": "string"}},
        "required": ["place"],
    },
)


class RoutePageState(RunStatusMixin, rx.State):
    stops: list[dict[str, Any]] = []
    path: list[list[float]] = []
    distance_km: float = 0.0
    duration_min: float = 0.0
    estimated: bool = False
    bounds: list[list[float]] = DEFAULT_BOUNDS
    routing: bool = False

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
