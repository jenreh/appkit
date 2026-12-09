# Tools Reference

Three kinds of tools, by where they run:

| Kind | Runs in | Defined with | Use for |
|---|---|---|---|
| Backend tool | Python, in the agent run | `@agent.tool` / `@agent.tool_plain` (pydantic-ai) | data, DB, APIs, computations, shared state |
| Frontend tool | the browser → a Reflex event handler | `FrontendToolSpec` + `ck.frontend_tools` | changing the page: Reflex state, map view, theme, navigation |
| Human in the loop | the browser, waits for a button click | `HitlSpec` + `ck.human_in_the_loop` | approvals and choices before the agent acts |

Tool cards (`ck.tool_renderers`) only *display* calls of any kind. Chat cards
(`ck.card_renderers`) display a tool's result as `mn.*` components: the agent answers
with a card, table or chart.

## Contents

- Backend tools (short; see runtime.md)
- Frontend tools: spec, handler, bridge helpers, timeouts
- Tool cards: `ToolRenderSpec`
- Chat cards: `card_payload`, `CardRenderSpec`, forms and buttons (`card_action`)
- Generative UI: `generative_ui_toolset`, `render_ui`, `UINode`
- Human in the loop: `HitlSpec`, `HitlOption`, continuing after approval
- Mirroring tool calls into Reflex state

## Backend tools

```python
@agent.tool_plain
def get_server_time() -> str:
    """Return the current server time in ISO format."""  # docstring = description
    return datetime.now(UTC).isoformat(timespec="seconds")
```

The agent sees the docstring and the typed parameters. Return a string or JSON-able
value; return `with_state_snapshot(...)` when the tool changed shared state.

## Frontend tools

### 1. Spec

```python
from appkit_copilotkit import FrontendToolSpec

SHOW_PLACE = FrontendToolSpec(
    name="show_place",
    description="Move the map to a known place.",
    parameters={  # plain JSON Schema, sent to the agent as-is
        "type": "object",
        "properties": {"place": {"type": "string", "enum": ["Berlin", "Vienna"]}},
        "required": ["place"],
    },
    follow_up=True,  # agent runs again with the result (default)
)
```

Define specs as module constants; they are serialized at compile time.

### 2. Register in the provider

```python
ck.frontend_tools([SHOW_PLACE, SET_COLOR], on_tool_call=PageState.handle_tool_call)
# timeout_ms defaults to config.tool_timeout_s * 1000 (60 s)
```

One `frontend_tools` component can hold all specs; dispatch by `name` in the handler.

### 3. Handler

```python
from appkit_copilotkit import reject_tool_call, resolve_tool_call, tool_call_expired


@rx.event
def handle_tool_call(
    self,
    tool_call_id: str,
    name: str,
    args: dict[str, Any],
    deadline_ms: float | None = None,
) -> EventSpec | None:
    if tool_call_expired(deadline_ms):  # browser already gave up
        logger.debug("Skipping expired frontend tool call: %s", name)
        return None
    if name != SHOW_PLACE.name:
        return reject_tool_call(tool_call_id, f"Unknown tool {name}")
    place = find_place(str(args.get("place", "")))
    if place is None:
        return reject_tool_call(tool_call_id, "Unknown place")
    self.bounds = place_bounds(place)  # change Reflex state
    return resolve_tool_call(tool_call_id, f"The map now shows {place.name}.")
```

- `resolve_tool_call(id, result)`: strings pass as-is, anything else as JSON. This is
  the tool result the agent reads.
- `reject_tool_call(id, message)`: the agent receives `Error: <message>`.
- Return exactly one of them (or `None` when expired). In a generator handler,
  `yield` it as the last event.
- `tool_call_expired(deadline_ms, tolerance_ms=5000)`: `False` without a deadline;
  `True` only when clearly late (clock skew tolerance).
- Validate `args` yourself: they come from the model.
- Keep it idempotent: a reconnect can deliver the same call twice.

How it works: the wrapper stores a promise per `tool_call_id` in
`window.__appkitCopilotkit`, dispatches `on_tool_call`, and the returned event calls
`window.__appkitCopilotkit.resolve/reject` via `rx.call_function`. After
`timeout_ms` the promise rejects on its own.

Async work in a frontend tool handler is fine (`async def`, `yield` intermediate
state, then `yield resolve_tool_call(...)`), but heavy work belongs in a backend tool.

## Tool cards: `ToolRenderSpec`

```python
from appkit_copilotkit import ToolRenderSpec

TOOL_CARDS = [
    ToolRenderSpec(name="plan_route", title="Plan route", arg_fields=["places"]),
    ToolRenderSpec(name="get_server_time", title="Server time"),
    ToolRenderSpec(
        name="add_todo",
        title="Add todo",
        arg_fields=["text"],
        show_result=True,
        status_labels={
            "inProgress": "Thinking",
            "executing": "Saving",
            "complete": "Saved",
        },
    ),
    ToolRenderSpec(name="*", title="Tool"),  # wildcard: every tool without its own spec
]

ck.tool_renderers(TOOL_CARDS, on_tool_call_rendered=PageState.handle_tool_rendered)
```

| Field | Default | Meaning |
|---|---|---|
| `name` | required | tool name, or `"*"` |
| `title` | tool name | card title |
| `arg_fields` | `None` = all args | which args to show, in order |
| `show_result` | `True` | show the result when complete |
| `status_labels` | built-in | badge text for `inProgress` / `executing` / `complete` |

Cards are Mantine cards (`@mantine/core`); the component mounts the app's
MantineProvider itself. They work for backend and frontend tools alike. Each card
carries `data-tool-status` (useful in browser tests).

## Chat cards: `card_payload`, `CardRenderSpec`

To answer a chat message with a card (KPIs, a table, a chart), a backend tool builds
it from `mn.*` components, turns it into data with `card_payload` and returns that.
`ck.card_renderers` draws the same Mantine components inside the assistant message.
The card is part of the tool result, so it stays in the chat history.

```python
from appkit_copilotkit import CardRenderSpec, card_payload


@agent.tool
def show_card(
    ctx: RunContext[StateDeps[SalesState]], topic: str = "monthly"
) -> dict | str:
    """Answer in the chat with a card of the monthly revenue."""
    rows = monthly_rows(ctx.deps.state)
    if not rows:
        return "No data for this selection."  # shown as text in the card
    card = mn.card(
        mn.text("Monthly revenue", fw=600),
        mn.area_chart(
            data=rows,
            data_key="month",
            h=220,
            series=[{"name": "revenue", "color": "blue.6"}],
        ),
        with_border=True,
        padding="md",
    )
    return card_payload(card, summary="Revenue rose 12% from Jan to Jun.")


# page, inside ck(...)
ck.card_renderers([CardRenderSpec(name="show_card", title="Card")])
```

- **Cards are data, not live components.** Allowed: every component of the
  `UICatalog` (all `mn.*` components: core, charts, dates, maps, schedule, ...),
  `rx.icon` (lucide) and plain HTML tags. Every prop must be a literal: no state
  vars, no `rx.cond`/`rx.foreach`, no event handlers. Anything else raises
  `CardError` when the tool builds the card, so compute values in Python first.
- The browser loads a library with `import()` the first time a card uses it
  (MapLibre only for map cards). `ck.card_renderers` lists every catalog library
  for this and installs its npm packages; pass `catalog=UICatalog(...)` to narrow it.
- `summary` is the short text meant for the model. The model gets the whole payload
  as the tool result, so keep cards small. With a scripted `FunctionModel`, check
  `is_card(part.content)` on the `ToolReturnPart` and reply with
  `part.content["summary"]` instead of the JSON.
- The card draws the **tool result** when it is a card, else the tool arguments; a
  string result (an error message) is shown as text with `CardRenderSpec.title`.
  `status_labels` sets the badge text per status.
- While the tool runs (or its libraries load) the card shows a skeleton.
  `on_tool_call_rendered` works as in `ck.tool_renderers`; its `result` is the whole
  card tree, so log only the name.
- Card nodes carry `data-appkit-card=<tool name>`, `data-tool-status` and, for cards
  with actions, `data-card-locked` (useful in browser tests).

### Forms and buttons in cards

Inputs with a `name` (`mn.text_input(name="city", label="City")`, select, checkbox,
switch, slider, date inputs, ...) are collected in the browser; they stay
uncontrolled, so set `default_value`, not `value`. A button with
`custom_attrs=card_action(...)` sends something to the agent as the user's next
message (agent: `ck.card_renderers(agent_id=...)`, default the chat's agent):

```python
from appkit_copilotkit import card_action

mn.button("Book", custom_attrs=card_action("submit", "Room booking"))
# -> "Room booking:\n- Name: Jens\n- Date: 2026-12-15\n- Catering: yes"
mn.button("No thanks", custom_attrs=card_action("message", "Not now, thanks."))
```

- `submit` checks `required` inputs first ("Required" under each empty one) and
  formats booleans as yes/no, lists comma-separated, empty values as `(empty)`.
- After an action the card locks (inputs and action buttons disabled). After a
  reload it locks again when a later user message of the thread starts with the
  card's heading (`"<heading>:"`) or equals one of its `message` texts.
- A click while the agent still runs is ignored.

## Generative UI: models design cards (`render_ui`)

`generative_ui_toolset()` gives a pydantic-ai agent two tools plus instructions that
list every catalog component:

- `describe_ui_components(names)`: props (type and doc) of components.
- `render_ui(spec, summary)`: a `UINode` tree, built with the real `mn.*` factories
  (Reflex checks prop types) and returned as a card. A bad spec raises `ModelRetry`
  with the exact problem (`root.children[2] (slider): unknown prop 'colr'; did you
  mean color?`), so the model fixes it; pydantic-ai stores that attempt as a
  `ToolReturnPart` with `outcome="retried"`.

```python
from appkit_copilotkit import GENERATIVE_UI_TOOL, generative_ui_toolset

agent = Agent("openai:gpt-5-mini", toolsets=[generative_ui_toolset()])
# page, inside ck(...)
ck.card_renderers([CardRenderSpec(name=GENERATIVE_UI_TOOL)], agent_id="designer")
```

A node is `{"type": "card", "props": {...}, "children": [...], "action": {...}}`:
`type` is a catalog name (`"button"`, `"card.section"`, `"bar_chart"`, `"map"`,
`"map.marker"`, `"marker.content"`, `"icon"`), props are snake_case literals, a
prop that takes a component may be a node, `action` is `{"kind": "submit" |
"message", "message": ...}`. `name` is allowed on every input (also slider,
rating). `render_ui_card(spec, summary)` / `build_component(spec)` do the same in
Python. Configured agents get the tools with `generative_ui: true`
(`CopilotKitAgentConfig`). Map pins need a `marker.content` child, and a `map` needs
a parent `box` with a height. Limits: 400 nodes, depth 24.

## Human in the loop: `HitlSpec`

```python
from appkit_copilotkit import HitlOption, HitlSpec

CONFIRM_CLEAR = HitlSpec(
    name="confirm_clear_route",
    description="Ask the user before removing the whole route.",
    parameters={
        "type": "object",
        "properties": {"message": {"type": "string"}},
        "required": ["message"],
    },
    title="Clear the route?",
    message_field="message",  # arg shown as the question
    # options default: Approve -> "approved" (green), Reject -> "rejected" (red, light)
)

PICK_MODE = HitlSpec(
    name="choose_mode",
    parameters={"type": "object", "properties": {"question": {"type": "string"}}},
    message_field="question",
    options=[
        HitlOption(label="Fast", value="fast", color="blue"),
        HitlOption(label="Scenic", value="scenic", color="teal", variant="light"),
        HitlOption(
            label="Cancel", value={"cancelled": True}, color="gray", variant="subtle"
        ),
    ],
)

ck.human_in_the_loop(
    [CONFIRM_CLEAR, PICK_MODE], on_tool_call_rendered=PageState.handle_tool_rendered
)
```

The HITL tool is a client tool: the agent calls it, the card shows the message and
one button per option, and the clicked option's `value` (JSON for non-strings)
becomes the tool result. The agent then continues (`follow_up=True`) and decides
what to do, e.g. call the backend tool `clear_route` only if the result is
`"approved"`. Tell the agent so in its instructions or the tool descriptions:

```python
@agent.tool
async def clear_route(ctx: RunContext[StateDeps[TripState]]) -> ToolReturn:
    """Remove every stop. Only call after the user approved confirm_clear_route."""
```

`HitlSpec` fields: `name`, `description`, `parameters`, `title`, `message_field`,
`arg_fields` (default: all but `message_field`), `options` (≥1), `status_labels`,
`follow_up`. `HitlOption`: `label`, `value`, `color` (`"blue"`), `variant` (`"filled"`).

## Mirroring tool calls into Reflex state

You cannot render Reflex components inside the chat. Instead, mirror calls and draw
them with `mn.*` anywhere on the page:

```python
@rx.event
def handle_tool_rendered(self, call: dict[str, Any]) -> None:
    if call.get("status") == "complete":
        entry = f"{call.get('name')}: {call.get('result')}"
        if entry not in self.tool_log:  # events can repeat after re-mount
            self.tool_log = [entry, *self.tool_log][:8]
```

Both `ck.tool_renderers` and `ck.human_in_the_loop` accept `on_tool_call_rendered`.
For HITL, `result` at `complete` is the chosen option value.
