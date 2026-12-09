# Shared State Reference

Shared state is a JSON object that both the agent and the page read and write: a
todo list, a trip plan, a form draft, a filter set. The agent's copy lives in the
AG-UI run (`RunAgentInput.state` in, `STATE_SNAPSHOT` out); the page's copy lives in
Reflex state. `ck.agent_state_sync` keeps them equal.

```
Reflex var  ──(state prop changes → agent.setState)──▶  CopilotKit agent  ──(next run)──▶  ctx.deps.state
Reflex var  ◀──(on_state_change)── STATE_SNAPSHOT ◀── tool returns with_state_snapshot(...)
```

## 1. The model (shared by agent and page)

```python
from pydantic import BaseModel


class Place(BaseModel):
    name: str
    lng: float
    lat: float


class TripState(BaseModel):
    stops: list[Place] = []
    path: list[list[float]] = []
    distance_km: float = 0.0
```

Give every field a default: the first run starts with `{}`.

## 2. Agent side

```python
from pydantic_ai import Agent, RunContext, ToolReturn
from pydantic_ai.ui import StateDeps
from appkit_copilotkit.backend.runtime import (
    AgentRegistration,
    state_deps_factory,
    with_state_snapshot,
)

trip_agent: Agent[StateDeps[TripState], str] = Agent(
    "openai:gpt-5-mini",
    deps_type=StateDeps[TripState],
)


@trip_agent.tool
async def add_stop(
    ctx: RunContext[StateDeps[TripState]], place: str
) -> ToolReturn | str:
    """Add a stop before the destination."""
    found = find_place(place)
    if found is None:
        return f"I don't know {place}."  # no change → plain result, no snapshot
    ctx.deps.state.stops.insert(max(len(ctx.deps.state.stops) - 1, 0), found)
    await update_route(ctx.deps.state)
    return with_state_snapshot(describe(ctx.deps.state), ctx.deps.state)


registry.register(
    AgentRegistration(
        agent_id="route_planner",
        agent=trip_agent,
        deps_factory=state_deps_factory(TripState),  # fresh StateDeps per run
    )
)
```

- `ctx.deps.state` is filled from the browser's state by the AG-UI adapter.
- Mutate it in place, then return `with_state_snapshot(result, state)`: the result
  goes to the model, the snapshot to the browser.
- `state_snapshot(state)` builds just the `StateSnapshotEvent` if you assemble a
  `ToolReturn` yourself.
- Use the first parameter annotation `RunContext[StateDeps[Model]]` directly; avoid a
  `type` alias there.
- A tool that only reads state (`route_summary`) returns a plain string.

## 3. Page side

```python
class RouteState(rx.State):
    stops: list[dict[str, Any]] = []
    path: list[list[float]] = []
    distance_km: float = 0.0

    @rx.var
    def agent_state(self) -> dict[str, Any]:  # what the agent gets
        return {"stops": self.stops, "path": self.path, "distance_km": self.distance_km}

    @rx.event
    def handle_state_change(self, state: dict[str, Any]) -> None:  # what the agent sent
        try:
            trip = TripState.model_validate(state)
        except ValidationError:
            logger.warning("Ignoring invalid state from the agent")
            return
        self.stops = [stop.model_dump() for stop in trip.stops]
        self.path = trip.path
        self.distance_km = trip.distance_km


ck.agent_state_sync(
    agent_id="route_planner",
    state=RouteState.agent_state,
    on_state_change=RouteState.handle_state_change,
)
```

- Validate incoming state with the same Pydantic model; never trust its shape.
- Keep key order and shape identical in both directions; then the echo guard
  (JSON comparison of the last exchanged state) suppresses ping-pong.
- Store plain dicts/lists in Reflex vars (`model_dump()`), not Pydantic objects.

## 4. Page edits flow back to the agent

Any change of the vars behind `agent_state` (a button, a form, a drag) is pushed with
`agent.setState` and the agent sees it in the next run:

```python
@rx.event
async def remove_stop(self, index: int):
    trip = TripState.model_validate(self.agent_state)
    if not 0 <= index < len(trip.stops):
        return
    del trip.stops[index]
    self.routing = True
    yield  # show a loading state
    await update_route(trip)  # reuse the same Python logic
    self.stops = [s.model_dump() for s in trip.stops]
    self.path = trip.path
    self.routing = False
```

Put the domain logic (validation, recompute) in a plain module used by both the agent
tools and the Reflex handlers, so the two sides cannot drift apart.

## Read-only alternative

If the agent only needs to *see* page data, use
`ck.agent_context(description=..., value=State.var)` instead: no model, no deps, no
snapshots. It arrives as extra instructions.

## Gotchas

- Without `deps_factory` the agent has `deps=None` and `ctx.deps.state` fails.
- A tool that mutates state but returns a string leaves the browser stale; the next
  run sends the stale state back and the change is lost.
- Large state travels with every run in both directions; keep geometry simplified,
  store ids instead of whole records.
- The state is per CopilotKit agent instance in the browser (per `agent_id`); it is
  not persisted. Restore it from Reflex state on page load: the sync pushes the
  Reflex value to the agent on mount.
