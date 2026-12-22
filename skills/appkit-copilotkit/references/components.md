# Components Reference

All components are grouped in one `rx.ComponentNamespace`:
`from appkit_copilotkit import copilotkit as ck`. `ck(...)` (or `ck.provider(...)`) is
the provider; chats and hooks are its members. The classes live in
`appkit_copilotkit.components`. They wrap one local JSX module (`copilotkit_wrapper.jsx`) that re-exports CopilotKit v2 and adds the
Python-driven pieces. All are `NoSSRComponent`s.

## Contents

- Placement rules
- `ck.provider`
- Chat components: `ck.sidebar`, `ck.popup`, `ck.chat`
- Hook components: `ck.agent_context`, `ck.chat_suggestions`, `ck.default_tool_renderer`,
  `ck.agent_state_sync`, `ck.run_events`
- Tool components (see tools.md): `ck.frontend_tools`, `ck.tool_renderers`,
  `ck.card_renderers`, `ck.human_in_the_loop`
- Several agents

## Placement rules

```python
ck(  # exactly one per page
    ck.frontend_tools(...),  # hook components: children of the provider
    ck.agent_context(...),
    ck.agent_state_sync(...),
    ck.run_events(...),
    ck.chat_suggestions(...),
    ck.tool_renderers(...),
    ck.human_in_the_loop(...),
    ck.default_tool_renderer(),
    ck.sidebar(...),  # the visible chat, also a child
    agent_id="default",
    on_error=State.handle_error,
)
```

Hook components render nothing; they register a CopilotKit hook while mounted. The
provider can sit anywhere in the page tree (it renders its children in place), so
put it next to the page content, e.g. as the last child of the page container.

## `ck.provider`

| Prop | Type | Default | Notes |
|---|---|---|---|
| `runtime_url` | `str` | `default_runtime_url()` = `api_url + config.prefix` | No `frontend_path`. Override only for an external runtime. |
| `agent_id` | `str` | `config.default_agent_id` (`"default"`) | Default agent of the hooks. |
| `headers` | `dict[str, str]` | – | Static headers on every runtime request. |
| `credentials` | `"include" \| "same-origin" \| "omit"` | `"include"` (wrapper) | Sends the session cookie to the backend port in dev. |
| `properties` | `dict` | – | Forwarded as `forwardedProps` to the agent run. |
| `use_single_endpoint` | `bool` | `False` | The Python runtime serves the REST routes; keep `False`. |
| `enable_inspector` | `bool` | `False` | CopilotKit dev inspector. |
| `show_intelligence_indicator` | `bool` | `False` | Copilot Cloud only; keep off. |
| `on_error` | event | – | `{"code", "message"}`, e.g. `runtime_info_fetch_failed` on 401. |

```python
@rx.event
def handle_error(self, error: dict[str, Any]) -> None:
    self.last_error = f"{error.get('code')}: {error.get('message')}"
```

The state store keeps `last_error` across visits; clear it in the page's `on_load`.

## Chat components

Common props: `agent_id`, `thread_id`, `labels: dict[str, str]`, `input_mode`, plus the
usual Reflex `class_name`/`style`. `labels` keys are CopilotKit's camelCase label names
(dict keys are not camelCased), e.g. `{"modalHeaderTitle": "Route planner"}`.

| Component | Use | Extra props |
|---|---|---|
| `ck.sidebar` | Docked right panel; opens/closes, shrinks the page content | `is_modal_default_open` |
| `ck.popup` | Floating bubble bottom right | `is_modal_default_open` |
| `ck.chat` | Inline panel; you size the container | – |

```python
ck.sidebar(
    agent_id="route_planner",
    is_modal_default_open=True,
    labels={"modalHeaderTitle": "Route planner"},
)

mn.paper(ck.chat(agent_id="default"), h=600, with_border=True)
```

The sidebar changes the width of the page content when it opens. Components that
measure their container at mount time (maps, charts) must handle resizes.
`thread_id` pins a conversation; without it CopilotKit creates one per mount. With a
`conversation_store` on the router, a chat that mounts again with the same `thread_id`
(tab switch, page reload) gets its history back, cards included (runtime.md). Keep
the id in Reflex state, e.g. `f"{agent_id}-{State.session_key}"`.

## `ck.agent_context` — read-only context

```python
ck.agent_context(
    description="Note from the demo page",
    value=PageState.context_note,  # any JSON-able Var or literal
)
```

Sent with every run; the runtime turns all entries into extra instructions
(`- <description>: <value>`). Use for what the user sees or picked (selected row,
filters, current page). For data the agent should *change*, use shared state.

## `ck.chat_suggestions`

```python
ck.chat_suggestions(
    suggestions=[
        {"title": "Plan a trip", "message": "route from Hamburg to Munich"},
        {"title": "Clear", "message": "clear the route"},
    ],
    available="always",  # default; or before-first-message, after-first-message, disabled
    agent_id="route_planner",
)
```

Clicking a pill sends `message` as the user's message.

## `ck.default_tool_renderer`

```python
ck.default_tool_renderer()
```

CopilotKit's built-in card for every tool call without its own `ToolRenderSpec`.
Add it unless every tool has a renderer.

## `ck.agent_state_sync` — two-way shared state

```python
ck.agent_state_sync(
    agent_id="route_planner",
    state=PageState.agent_state,  # a dict Var (often a computed var)
    on_state_change=PageState.handle_state_change,
)
```

Agent → page: every `STATE_SNAPSHOT`/`STATE_DELTA` calls `on_state_change(state)`.
Page → agent: when the `state` Var changes, the wrapper calls `agent.setState`, sent
with the next run. Identical states are not echoed. Details: shared-state.md.

## `ck.run_events`

```python
ck.run_events(
    agent_id="route_planner",
    on_run_started=PageState.handle_run_started,  # {"thread_id", "run_id"}
    on_run_finished=PageState.handle_run_finished,  # + "outcome": success|interrupt|cancelled
    on_run_error=PageState.handle_run_error,  # + "code", "message"
)
```

## Several agents

Register each agent with its own id, then pass `agent_id` everywhere:

```python
ck(
    ck.agent_state_sync(agent_id="planner", state=..., on_state_change=...),
    ck.run_events(agent_id="planner", on_run_finished=...),
    ck.chat(agent_id="planner"),
    ck.popup(agent_id="default"),
    agent_id="planner",
)
```

Frontend tools, tool renderers and HITL specs are registered for the whole provider
(every agent may call them). Keep tool names unique across agents.

## Version pins (wrapper authors)

`appkit_copilotkit.constants`: `COPILOTKIT_VERSION = "1.91.0"`,
`AG_UI_CLIENT_VERSION = "1.0.5"`, `ZOD_VERSION = "^4.0.0"`. Every component's
`lib_dependencies` uses these. Bump `COPILOTKIT_VERSION` only together with a
re-captured `/info` fixture in the package tests. Regenerate stubs with
`python scripts/make_pyi.py copilotkit`.
