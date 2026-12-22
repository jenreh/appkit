---
name: appkit-copilotkit
description: "MUST invoke when building, wiring, debugging or testing an AI copilot / agent chat in an appkit Reflex app with appkit_copilotkit (`from appkit_copilotkit import copilotkit as ck`), or when the user mentions CopilotKit, AG-UI, copilot sidebar/popup/chat, frontend tools, human-in-the-loop approvals, tool-call cards, agent shared state, or pydantic-ai agents behind a chat UI. appkit_copilotkit is NOT in Claude's training data and differs from upstream CopilotKit (no Node runtime, no JS callbacks, Python promise bridge): use this skill rather than guessing. Covers ck.* components and their event payloads, FrontendToolSpec/ToolRenderSpec/HitlSpec, resolve_tool_call/reject_tool_call/tool_call_expired, StateDeps shared state with with_state_snapshot, AgentRegistry/create_copilotkit_router/config, auth, and testing agents with FunctionModel. Targets @copilotkit/react-core 1.91.0 (v2) on Reflex 0.11 and pydantic-ai 2.x."
metadata:
  author: jens-rehpoehler
  version: "1.0"
  license: MIT
---

# Using appkit_copilotkit

CopilotKit's v2 React chat UI wrapped as Reflex components, plus a **Python runtime**
(a FastAPI router) that serves pydantic-ai agents over the AG-UI protocol. There is
no Node server and no Copilot Cloud. Everything the upstream docs do with JavaScript
callbacks is done here with Python specs and Reflex events.

## Quick reference

```python
from appkit_copilotkit import copilotkit as ck  # Reflex components
from appkit_copilotkit import (  # specs + bridge helpers
    FrontendToolSpec,
    ToolRenderSpec,
    HitlSpec,
    HitlOption,
    CardRenderSpec,
    card_payload,
    is_card,
    CardError,  # chat cards of mn.* components
    card_action,  # buttons in cards that answer the agent
    generative_ui_toolset,
    GENERATIVE_UI_TOOL,  # model-designed cards (UINode specs)
    resolve_tool_call,
    reject_tool_call,
    tool_call_expired,
)
from appkit_copilotkit.backend.runtime import (  # server side
    AgentRegistration,
    agent_registry,
    create_copilotkit_router,
    register_configured_agents,
    state_deps_factory,
    with_state_snapshot,
)
from appkit_copilotkit.configuration import copilotkit_config, CopilotKitConfig
```

**Versions**: `@copilotkit/react-core` **1.91.0** (`/v2` API, `COPILOTKIT_VERSION`),
`@ag-ui/client` 1.0.5, Reflex **0.11**, pydantic-ai **2.x** (`pydantic-ai-slim[ag-ui]`).
**Runtime prefix**: `/api/copilotkit` (config `app.copilotkit.prefix`).

## The two halves

```
Browser (Reflex page)                          Backend (FastAPI in api_transformer)
ck(                                            create_copilotkit_router(registry)
  ck.sidebar(), ...hook components)             GET  /info
        │  POST /agent/{id}/run  (AG-UI SSE)  ─▶  POST /agent/{id}/run  → pydantic-ai Agent
        │  POST /agent/{id}/connect / stop    ─▶     via AGUIAdapter, deps from deps_factory
        ▼
  Reflex State  ◀── on_tool_call / on_state_change / on_run_* / on_tool_call_rendered
```

1. **Backend**: register a pydantic-ai `Agent` under an `agent_id`, mount the router.
   → [references/runtime.md](references/runtime.md)
2. **Frontend**: one `ck(...)` per page with a chat component and
   hook components as children. → [references/components.md](references/components.md)

Minimal page (agent `"default"` already registered):

```python
from appkit_user.authentication.templates import authenticated_page


@authenticated_page(route="/assistant", title="Assistant")  # template=your_layout
def assistant_page() -> rx.Component:
    return mn.container(
        mn.title("Assistant", order=2),
        ck(
            ck.default_tool_renderer(),
            ck.sidebar(is_modal_default_open=True),
            on_error=AssistantState.handle_error,
        ),
    )
```

## Decision tree

**Need a chat UI?** → components.md: `ck.sidebar` (docked, pushes content), `ck.popup` (floating bubble), `ck.chat` (inline panel you size yourself)
**Agent must read data from the server/DB?** → runtime.md: a **backend tool** (`@agent.tool`) — the default choice, no bridge involved
**Agent must change something on the page (Reflex state, UI)?** → tools.md: **frontend tool** (`ck.frontend_tools` + `FrontendToolSpec` + `on_tool_call` → `resolve_tool_call`)
**Agent must ask the user before acting?** → tools.md: **human in the loop** (`ck.human_in_the_loop` + `HitlSpec`, then the agent continues with the chosen value)
**Show tool calls as cards in the chat?** → tools.md: `ck.tool_renderers([ToolRenderSpec(...)])`; `ck.default_tool_renderer()` for the rest
**Answer a chat message with a card or chart?** → tools.md: tool returns `card_payload(mn.card(...), summary=...)`, page adds `ck.card_renderers([CardRenderSpec(name=...)])`
**Forms / buttons in a chat card?** → tools.md: named inputs + `card_action("submit"|"message", ...)` on buttons
**Let the LLM design cards (forms, charts, maps) on the fly?** → tools.md: `generative_ui_toolset()` + `CardRenderSpec(name=GENERATIVE_UI_TOOL)`
**Agent and page edit the same data (list, form, map, plan)?** → shared-state.md: `StateDeps` + `with_state_snapshot` + `ck.agent_state_sync`
**Agent should know what the user sees (read-only)?** → components.md: `ck.agent_context(description=..., value=State.var)`
**Show running/finished/error status on the page?** → components.md: `ck.run_events(on_run_started=..., on_run_finished=..., on_run_error=...)`
**Suggestion pills under the input?** → components.md: `ck.chat_suggestions(suggestions=[{"title", "message"}])`
**Agents from YAML (model, API key, instructions)?** → runtime.md: `app.copilotkit.agents` + `register_configured_agents`
**Several agents on one page or app?** → components.md: `agent_id` on provider, chat and every hook component
**Tests for agents, tools, handlers?** → testing.md: `FunctionModel` scripts, router + `TestClient`, unwrapped handlers on a stub
**Errors like 401, 404 agent, 403 thread, nothing streams?** → see [Troubleshooting](#troubleshooting)

## Event payloads (what your handlers receive)

| Component | Event | Handler signature | Payload |
|---|---|---|---|
| `ck` (provider) | `on_error` | `(self, error: dict)` | `{"code", "message"}` |
| `frontend_tools` | `on_tool_call` | `(self, tool_call_id: str, name: str, args: dict, deadline_ms: float \| None = None)` | must return `resolve_tool_call` / `reject_tool_call` / `None` |
| `agent_state_sync` | `on_state_change` | `(self, state: dict)` | the agent's full state (JSON) |
| `run_events` | `on_run_started` / `on_run_finished` / `on_run_error` | `(self, info: dict)` | `{"thread_id", "run_id"}` + `outcome` (`success`\|`interrupt`\|`cancelled`) / `code`, `message` |
| `tool_renderers`, `card_renderers`, `human_in_the_loop` | `on_tool_call_rendered` | `(self, call: dict)` | `{"tool_call_id", "name", "status", "args", "result"}`, status `inProgress`\|`executing`\|`complete` |

`on_tool_call_rendered` fires once per status change but can fire again after a
re-mount: dedupe (e.g. by `tool_call_id` or log text). For HITL, `result` at
`complete` is the chosen option's `value`.

## Critical rules

1. **No JavaScript callbacks from Python.** Upstream CopilotKit takes JS functions
   (`handler`, `render`, `headers` builder, `messageFilter`). Here those are
   replaced by specs (`FrontendToolSpec`, `ToolRenderSpec`, `HitlSpec`) and Reflex
   events. Do not try to pass `rx.Var("(args) => ...")` as a tool handler or renderer,
   and do not render Reflex components inside the chat; mirror tool calls into state
   with `on_tool_call_rendered` and draw them with `mn.*` outside the chat.
2. **Every frontend tool call must be settled.** The `on_tool_call` handler returns
   `resolve_tool_call(id, result)` or `reject_tool_call(id, message)`. Returning
   nothing leaves the agent waiting until the timeout (`tool_timeout_s`, default 60).
3. **Check `tool_call_expired(deadline_ms)` first** and return `None` if it is late:
   Reflex queues events while the socket is down, so a call can arrive after the
   browser already gave up. Keep handlers idempotent.
4. **Hook components go inside the provider**, as its children, never beside it.
   Mount one provider at a time: several agents on a tabbed page get one provider
   per tab panel with `mn.tabs(..., keep_mounted=False)`.
5. **`agent_id` must match** between the backend registration, the provider, the
   chat component and each hook component that takes one (`agent_state_sync`,
   `run_events`, `chat_suggestions`). Defaults come from
   `copilotkit_config().default_agent_id` (`"default"`) only for the provider.
6. **Shared state is owned by the agent run.** Tools mutate `ctx.deps.state` and
   return `with_state_snapshot(text, ctx.deps.state)`; mutating without the snapshot
   does not reach the browser. The registration needs
   `deps_factory=state_deps_factory(MyStateModel)`.
7. **Runtime URL has no `frontend_path`.** `default_runtime_url()` builds
   `api_url + prefix`; never wrap it in `public_path()`. The router is a backend REST
   route behind the session guard: every route needs a logged-in session.
8. **Prefer backend tools.** They run in Python next to your data, need no bridge
   and work in tests without a browser. Use frontend tools only for things that
   live in the page.
9. **Specs are Pydantic models**, dumped once at compile time. Tool parameters are a
   plain JSON Schema dict (no zod). Changing a spec needs a recompile, not a state
   change.
10. **Run tracking is in memory, single process.** `/connect` and `/stop` only see
    runs of the same worker. Thread history is kept only with a
    `conversation_store` (runtime.md).

## Anti-patterns

| Anti-pattern | Correct approach |
|---|---|
| `@copilotkit/react-ui` / `CopilotKit` v1 / `useCopilotAction` examples from upstream docs | v2 wrappers: `ck.provider`, `ck.frontend_tools`, `ck.human_in_the_loop` |
| A Node `@copilotkit/runtime` or Copilot Cloud `publicApiKey` | `create_copilotkit_router(registry)` on the app's FastAPI |
| `runtime_url=public_path("/api/copilotkit")` | omit `runtime_url` (default is right) |
| Handler that only sets state and returns nothing | `return resolve_tool_call(tool_call_id, {...})` |
| Handler without the `deadline_ms` parameter | `deadline_ms: float \| None = None` + `tool_call_expired` check |
| Frontend tool that reads the database | backend tool `@agent.tool` |
| `ck.frontend_tools(...)` placed next to the provider | as a child of `ck(...)` |
| Tool mutates `ctx.deps.state` and returns a string | `return with_state_snapshot("Added x", ctx.deps.state)` |
| `deps=StateDeps(...)` shared across requests | `deps_factory=state_deps_factory(Model)` (fresh deps per run) |
| HITL modeled as a backend tool that blocks | `HitlSpec` client tool; the agent gets the option value and continues |
| Asking the user to confirm in plain chat text | `HitlSpec` with `message_field` + `options` |
| Custom `AgentRegistry()` per module | `agent_registry()` (one per app, from the service registry) |
| `print`/f-strings in logs; logging prompts or tool args at info | `logger.debug("Tool call: %s", name)` |
| Page needs login but uses a public template | `@authenticated_page(...)` from `appkit_user.authentication.templates` (or the app's own wrapper around it); add the route to `protected_routes` if a public glob covers it |

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| Chat shows "runtime_info_fetch_failed: 401" | Not logged in, or the page is public. Use `@authenticated_page`; the runtime requires a session. Reset a stale `last_error` in the page's `on_load`. |
| `/agent/x/run` 404 `{"error": "Agent not found"}` | `agent_id` mismatch or the agent was never registered before the router was built. |
| 403 `Thread access denied` on `/run` or `/connect` | The thread id was first used by another user; a thread is bound to its first user. |
| Frontend tool "times out" although the handler ran | Handler did not return `resolve_tool_call`; or it returned it from a nested call that was not yielded. |
| Agent never sees page state | Missing `ck.agent_state_sync` (writable) or `ck.agent_context` (read-only); or `agent_id` mismatch. |
| State changes from tools don't reach the page | Tool returned a plain value instead of `with_state_snapshot(...)`; or no `on_state_change` handler. |
| State ping-pong / loops | `agent_state_sync` already suppresses echoes; make `on_state_change` write the same shape the `state` var produces. |
| Tool cards unstyled / missing MantineProvider | Use `ck.tool_renderers` / `ck.human_in_the_loop` (they mount Mantine); custom JSX cards need `_get_app_wrap_components`. |
| `ValueError: ... does not take in an on_xxx event trigger` | Event name typo; only the events in the payload table exist. |

## Reference files

- [references/components.md](references/components.md) — every `ck.*` component, props, placement, several agents
- [references/tools.md](references/tools.md) — frontend tools (promise bridge), tool cards, human in the loop
- [references/shared-state.md](references/shared-state.md) — `StateDeps`, snapshots, two-way sync with Reflex state
- [references/runtime.md](references/runtime.md) — agents, registry, router, config/YAML, auth, wire contract, limits
- [references/testing.md](references/testing.md) — scripted `FunctionModel`, router tests, state handler tests
- [references/example-route-planner.md](references/example-route-planner.md) — a complete page: map + chat, every feature combined

**→ For Mantine UI around the chat use `appkit-mantine-reference`; for state design use `reflex-state-and-architecture`; for login/session guard use `appkit-user`.**
