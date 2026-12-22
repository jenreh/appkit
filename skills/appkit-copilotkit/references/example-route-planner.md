# Complete Example: Route Planner (map + chat)

Every feature in one page: a chat plans a road trip; backend tools change shared
state; the page draws it on `mn.map` and can edit it; a frontend tool moves the map;
clearing asks for approval. Full source in the appkit repo:
`app/route_planner.py` (domain logic), `app/copilotkit_route_demo.py` (agent),
`app/pages/examples/copilotkit_route_examples.py` (the "Route planner" tab of
`/examples/copilotkit`, next to the todo and sales dashboard tabs).

## Domain module (shared by agent and page)

```python
class Place(BaseModel):
    name: str
    lng: float
    lat: float


class TripState(BaseModel):
    stops: list[Place] = []
    path: list[list[float]] = []
    distance_km: float = 0.0
    duration_min: float = 0.0
    estimated: bool = False


class PlaceSearchError(Exception): ...


async def locate(query: str) -> Place | None: ...  # any place (Photon search)
async def update_route(
    trip: TripState,
) -> TripState: ...  # OSRM, straight-line fallback
def describe(
    trip: TripState,
) -> str: ...  # "A → B: 600 km, about 6 h 00 min (by road)."
def bounds_for(points: list[list[float]]) -> list[list[float]]: ...
def place_bounds(place: Place) -> list[list[float]]: ...
```

## Agent

```python
ROUTE_AGENT_ID = "route_planner"
SHOW_PLACE_TOOL = "show_place"  # frontend tool (page)
CONFIRM_CLEAR_ROUTE_TOOL = "confirm_clear_route"  # HITL (page)

route_agent: Agent[StateDeps[TripState], str] = Agent(
    deps_type=StateDeps[TripState], name=ROUTE_AGENT_ID, instructions=INSTRUCTIONS
)  # the model comes per run from prepare_run (app/copilotkit_model.py)


async def _changed(trip: TripState) -> ToolReturn:
    await update_route(trip)
    return with_state_snapshot(describe(trip), trip)


@route_agent.tool
async def plan_route(
    ctx: RunContext[StateDeps[TripState]], places: list[str]
) -> ToolReturn | str:
    """Replace the route with the given places, in travel order."""
    stops, unknown = await resolve_places(places, ctx.deps.state.stops)
    if unknown:
        return unknown_places_message(unknown)
    if len(stops) < 2:
        return "A route needs a start and a destination."
    ctx.deps.state.stops = stops
    return await _changed(ctx.deps.state)


@route_agent.tool
def route_summary(ctx: RunContext[StateDeps[TripState]]) -> str:
    """Stops, distance and driving time of the current route."""
    return describe(ctx.deps.state)


@route_agent.tool
async def clear_route(ctx: RunContext[StateDeps[TripState]]) -> ToolReturn:
    """Remove every stop. Only call after the user approved confirm_clear_route."""
    ctx.deps.state.stops = []
    await update_route(ctx.deps.state)
    return with_state_snapshot("The route is cleared.", ctx.deps.state)


def register_route_agent(registry: AgentRegistry) -> None:
    registry.register(
        AgentRegistration(
            agent_id=ROUTE_AGENT_ID,
            agent=route_agent,
            display_name="Route planner",
            deps_factory=state_deps_factory(TripState),
        )
    )
```

## Page

```python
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
    ToolRenderSpec(name="route_summary", title="Route summary"),
    ToolRenderSpec(name="clear_route", title="Clear route"),
    ToolRenderSpec(name=SHOW_PLACE_TOOL, title="Show place", arg_fields=["place"]),
]


class CopilotKitRouteState(rx.State):
    stops: list[dict[str, Any]] = []
    path: list[list[float]] = []
    distance_km: float = 0.0
    duration_min: float = 0.0
    estimated: bool = False
    bounds: list[list[float]] = DEFAULT_BOUNDS
    run_status: str = "idle"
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

    def _apply(self, trip: TripState, *, refit: bool) -> None:
        self.stops = [s.model_dump() for s in trip.stops]
        self.path, self.distance_km = trip.path, trip.distance_km
        self.duration_min, self.estimated = trip.duration_min, trip.estimated
        if refit and trip.stops:
            self.bounds = bounds_for(trip.path or [[s.lng, s.lat] for s in trip.stops])

    @rx.event
    def handle_state_change(self, state: dict[str, Any]) -> None:
        try:
            trip = TripState.model_validate(state)
        except ValidationError:
            return
        stops = [s.model_dump() for s in trip.stops]
        self._apply(trip, refit=stops != self.stops or trip.path != self.path)

    @rx.event
    async def handle_tool_call(
        self,
        tool_call_id: str,
        name: str,
        args: dict[str, Any],
        deadline_ms: float | None = None,
    ) -> EventSpec | None:
        if tool_call_expired(deadline_ms):
            return None
        if name != SHOW_PLACE.name:
            return reject_tool_call(tool_call_id, f"Unknown tool {name}")
        place = await locate(str(args.get("place", "")))
        if place is None:
            return reject_tool_call(tool_call_id, "Unknown place")
        self.bounds = place_bounds(place)
        return resolve_tool_call(tool_call_id, f"The map now shows {place.name}.")

    @rx.event
    def reset_run_status(self) -> None:
        self.run_status, self.last_error = "idle", ""

    # + handle_run_started/finished/error, handle_error, remove_stop, reverse_route


def _map() -> rx.Component:
    return rx.box(
        mn.map(
            mn.map.controls(show_zoom=True, show_fullscreen=True),
            rx.cond(
                CopilotKitRouteState.path.length() >= 2,
                mn.map.route(coordinates=CopilotKitRouteState.path, width=5),
            ),
            rx.foreach(CopilotKitRouteState.stops, _marker),
            bounds=CopilotKitRouteState.bounds,  # fits the route; no center/zoom
            bounds_padding=56,
            bounds_max_zoom=10,
        ),
        height="560px",
        w="100%",
    )


def _copilot() -> rx.Component:
    S = CopilotKitRouteState
    return ck(
        ck.frontend_tools([SHOW_PLACE], on_tool_call=S.handle_tool_call),
        ck.agent_state_sync(
            agent_id=ROUTE_AGENT_ID,
            state=S.agent_state,
            on_state_change=S.handle_state_change,
        ),
        ck.run_events(
            agent_id=ROUTE_AGENT_ID,
            on_run_started=S.handle_run_started,
            on_run_finished=S.handle_run_finished,
            on_run_error=S.handle_run_error,
        ),
        ck.chat_suggestions(
            agent_id=ROUTE_AGENT_ID,
            suggestions=[
                {"title": "Plan a trip", "message": "route from Hamburg to Munich"},
                {"title": "Clear route", "message": "clear the route"},
            ],
        ),
        ck.tool_renderers(TOOL_CARDS, on_tool_call_rendered=S.handle_tool_rendered),
        ck.human_in_the_loop(
            [CONFIRM_CLEAR_ROUTE], on_tool_call_rendered=S.handle_tool_rendered
        ),
        ck.default_tool_renderer(),
        ck.sidebar(
            agent_id=ROUTE_AGENT_ID,
            is_modal_default_open=True,
            labels={"modalHeaderTitle": "Route planner"},
        ),
        agent_id=ROUTE_AGENT_ID,
        on_error=S.handle_error,
    )


def route_tab() -> rx.Component:  # a panel of the tabbed /examples/copilotkit page
    return mn.stack(
        mn.grid(
            mn.grid_col(_map(), span={"base": 12, "lg": 8}),
            mn.grid_col(trip_card(), span={"base": 12, "lg": 4}),
        ),
        _copilot(),
    )


@authenticated(  # the appkit app's own wrapper around authenticated_page
    route="/examples/copilotkit",
    title="CopilotKit",
    navbar=app_navbar(),
    with_header=False,
    on_load=[CopilotKitRouteState.reset_run_status, ...],
)
def copilotkit_examples() -> rx.Component:
    return mn.tabs(
        mn.tabs.list(...),
        mn.tabs.panel(route_tab(), value="route"),
        ...,
        default_value="todos",
        keep_mounted=False,  # one provider (and sidebar) mounted at a time
    )
```

Wiring: `register_route_agent(agent_registry())` in `app/app.py` before
`create_copilotkit_router(...)`; add `/examples/copilotkit` to
`protected_routes` because `/examples/*` is public.

Lessons from building it:
- The sidebar shrinks the page after the map mounts; drive the camera with `bounds`
  (fitted in the browser) instead of computing `center`/`zoom` in Python.
- `mn.marker.label` must be inside `mn.marker.content`.
- Route geometry from a public routing API: keep a straight-line fallback so the
  demo works offline, and mark the result as an estimate.
