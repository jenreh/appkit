# Runtime Reference (backend)

`appkit_copilotkit.backend.runtime` implements the CopilotKit runtime wire contract in
Python. It runs pydantic-ai agents through `pydantic_ai.ui.ag_ui.AGUIAdapter`.

## Contents

- Wiring into an appkit app
- Agents and `AgentRegistration`
- Agents from configuration (YAML)
- Instructions and agent context
- Auth and thread ownership
- Wire contract
- Options per run: `prepare_run`
- Errors, limits and stopped runs
- Thread history: `conversation_store`
- Limits

## Wiring into an appkit app

```python
# app/app.py
from appkit_copilotkit.backend.runtime import (
    agent_registry,
    create_copilotkit_router,
    register_configured_agents,
)
from appkit_copilotkit.configuration import copilotkit_config

copilotkit_settings = copilotkit_config()
if copilotkit_settings.enabled:
    agents = agent_registry()  # one per app (service registry)
    register_configured_agents(agents, copilotkit_settings)
    register_route_agent(agents)  # your code-defined agents
    api_app.include_router(create_copilotkit_router(agents))

app = rx.App(api_transformer=[api_app, add_session_guard, add_https_middleware])
```

- Register agents **before** building the router is not required (lookup is per
  request), but do it at import time so `/info` lists them.
- `create_copilotkit_router(registry=None, prefix=None, tracker=None, keep_alive_s=None,
  conversation_store=None, activity=None, required_role=None)`: unset arguments come
  from `CopilotKitConfig` and `agent_registry()`.
- Do not add `CORSMiddleware`; Reflex handles CORS for the dev ports.
- The config section must be on the app config so it gets registered:
  `copilotkit: CopilotKitConfig | None = None` in the app's `ApplicationConfig`.

## Agents

```python
from pydantic_ai import Agent
from appkit_copilotkit.backend.runtime import AgentRegistration

support_agent: Agent[None, str] = Agent(
    "openai:gpt-5-mini",
    instructions="You answer questions about the user's orders. Be brief.",
    defer_model_check=True,  # don't resolve the provider at import time
)


@support_agent.tool_plain
async def find_order(order_id: str) -> str:
    """Look up an order by id."""
    ...


agent_registry().register(
    AgentRegistration(
        agent_id="support",
        agent=support_agent,
        description="Order support",
        display_name="Support",
        deps_factory=None,  # or state_deps_factory(Model) / a custom factory
    )
)
```

`deps_factory(user: User) -> deps` runs per request with the logged-in
`appkit_user` `User`. Use it to pass the user id (for per-user DB queries) or fresh
`StateDeps`:

```python
@dataclass
class SupportDeps:
    user_id: int


AgentRegistration(
    agent_id="support",
    agent=support_agent,
    deps_factory=lambda user: SupportDeps(user_id=user.user_id),
)
```

Never take the user id from tool arguments or agent state: the model controls those.
Registering the same `agent_id` twice replaces the first (with a warning).

DB access in tools: use `get_asyncdb_session()` / the session manager, not
`rx.session()` (tools run outside the Reflex event lifecycle).

## Agents from configuration

```yaml
app:
  copilotkit:
    enabled: true
    prefix: /api/copilotkit
    default_agent_id: assistant
    tool_timeout_s: 60          # browser wait for frontend tools
    keep_alive_s: 15            # SSE keep-alive comment interval
    agents:
      assistant:
        model: openai:gpt-5-mini
        api_key: secret:openai-api-key   # SecretStr; omit to use the provider's env var
        instructions: You are a helpful assistant.
        description: General assistant
        display_name: Assistant
```

`register_configured_agents(registry, config)` creates plain chat agents (no tools).
For tools, define the agent in code and optionally take the model from config with
`build_model(CopilotKitAgentConfig)`. Env override: `APP__COPILOTKIT__TOOL_TIMEOUT_S=30`.

## Instructions and agent context

The runtime passes `useAgentContext` entries (`ck.agent_context`) as extra
`instructions` on each run (`- description: value` lines), because the AG-UI adapter
ignores `RunAgentInput.context`. Frontend tools and HITL specs arrive as
`RunAgentInput.tools` and become an external toolset: the model can call them, the
run ends with the tool call, and the browser starts the next run with the result.

## Auth and thread ownership

- Every route depends on `RequiredSession` (appkit-user `http_guard`): no session →
  401. The router path must not be listed in `public_routes`.
- A thread id is bound to the first user who runs it (`RunTracker.claim`); another
  user gets 403 on `/run` and `/connect`.
- Logs: `logger.debug` for runs, never prompts or tool args at info level.

## Wire contract

| Route | Behavior |
|---|---|
| `GET {prefix}/info` | `{version, agents: {id: {name, description, className}}, mode: "sse", ...}`; Intelligence features off |
| `POST {prefix}/agent/{id}/run` | AG-UI `RunAgentInput` (camelCase) → `text/event-stream` of AG-UI events; 404 `{"error": "Agent not found"}` for unknown ids |
| `POST {prefix}/agent/{id}/connect` | body `{threadId}`: with a `conversation_store`, the stored messages as one `MESSAGES_SNAPSHOT`; an active run is replayed from its start and followed live, after the messages before its answer; without both an empty stream |
| `POST {prefix}/agent/{id}/stop/{thread_id}` | cancels the active run → `{"stopped": true}` |

Each `/run` drives the agent in a background task (`ActiveRun`) that fans SSE frames
out to subscribers; a client disconnect does not stop the run, `/stop` does, and a new
run on the same thread cancels the old one. Idle streams get `": keep-alive\n\n"`.

## Options per run: `prepare_run`

`prepare_run(user, run_input) -> RunOptions` decides everything that may differ from
run to run of one shared agent: `deps`, `model`, `model_settings`, `toolsets`,
`capabilities`, `instructions`, `notices`, `max_requests` and `on_finish`.

```python
from appkit_copilotkit.backend.runtime import RunOptions, RunOutcome, RunRejectedError


async def prepare(user: User, run_input: RunAgentInput) -> RunOptions:
    props = run_input.forwarded_props or {}  # untrusted: comes from the browser
    if props.get("model") not in allowed_models(user):
        raise RunRejectedError("model_denied", "This model is not available.")

    async def finish(outcome: RunOutcome) -> None:
        await track(user.user_id, outcome.status, outcome.usage)

    return RunOptions(model=props["model"], on_finish=finish)


AgentRegistration(agent_id="chat", agent=agent, prepare_run=prepare)
```

- Set either `prepare_run` or `deps_factory`; both raise `ValueError`.
- `RunRejectedError(code, message)` ends the run with that code and message.
- `mcp_app_handler` and `surface_action_handler` answer MCP App pages and clicks on
  surfaces that a server drew, without asking the model.
- `activity=ThreadActivity()` on the router tells a page which threads of a user are
  running, done or failed (`activity.statuses(user_id)`).
- `required_role="..."` on the router closes all its routes to users without the role.

## Errors, limits and stopped runs

- The browser gets a code (`run_failed`, `model_rate_limited`, `model_overloaded`) and
  a general text; the real error is in the server log. `expose_errors=True` on the
  registration sends the real text. Use it for demos only.
- `RunOptions.max_requests` (default 50) limits the model requests of one turn, not of
  the whole thread.
- With a store, a stopped run keeps its partial answer and a failed run keeps the
  question.

## Thread history: `conversation_store`

Pass a pydantic-ai `ConversationStore` to keep each thread on the server.
`conversation_store(config)` builds the one `CopilotKitConfig.conversation_store`
names (`none` | `memory` | `database`, default `memory`):

```python
from appkit_copilotkit.backend.runtime import conversation_store

api_app.include_router(
    create_copilotkit_router(
        agents, conversation_store=conversation_store(copilotkit_settings)
    )
)
```

```yaml
app:
  copilotkit:
    conversation_store: database
```

- Each run loads the stored thread before it starts and saves what it added. Threads
  are scoped per user (`history_scope(user_id)` → `"user:<id>"`).
- `/connect` from a chat that mounts again with the same `thread_id` gets the stored
  messages back, including tool calls and their cards.
- `memory` (`InMemoryConversationStore`) lives in one process and is lost on
  restart or dev reload, which can also drop a pending approval's tool result.
- `database` (`SqlConversationStore`) keeps threads in the app database through
  `get_asyncdb_session()`. It needs the tables `copilotkit_conversations` and
  `copilotkit_conversation_entries` (Alembic migration
  `2026_12_09_add_copilotkit_conversations.py`; write your own app's by hand, no
  autogenerate) and the database `encryption_key`: message contents, titles,
  metadata and pending tool calls are encrypted at rest. Pass
  `SqlConversationStore(session_factory)` to use another async session (tests use
  a SQLite file, see testing.md).
- Revision checks are atomic (`UPDATE ... WHERE revision = ...`), so two writers of
  one thread get `ConversationConflict` instead of overwriting each other. `delete`
  also removes the messages no other thread or branch still reaches.
- Pin `thread_id` on the chat component (components.md), otherwise every mount starts
  a new thread and nothing is restored.

## Limits

- Run tracking is in memory and single process: `/connect` and `/stop` only reach
  runs of the same worker. Multi-worker deployments need sticky sessions.
- Replay buffer: 50,000 frames per run; beyond that `/connect` sends only the stored
  messages (without a store an empty stream).
- Thread history needs a `conversation_store`; there are no `threadEndpoints`
  (no thread list or delete API).
- No Copilot Cloud / Intelligence, transcription, A2UI function calls (`callMcpTool`) or v1 API.
- A2UI (v1.0) is supported: see the A2UI section below.

## A2UI surfaces

Set `a2ui: true` on an agent (or register `AgentRegistration(a2ui=True)`) and
mount the provider with `ck(..., a2ui=True)`. The agent gets `render_a2ui`,
`update_a2ui_data` and `delete_a2ui_surface` (`appkit_copilotkit.a2ui_tools`).
The model writes the surface in A2UI Express, `root = ...` first; the runtime
streams the growing surface as `a2ui-surface` activity snapshots while the tool
arguments arrive, and rebuilds surfaces from the stored history on reload.
Clicks come back as `forwardedProps.a2uiAction` and become a hidden user
message. Catalogs: the standard basic catalog and the appkit Mantine catalog
(charts, tables, MapLibre map) from `appkit-a2ui`. `render_ui` is unchanged.
Limits: `a2ui_catalogs` of the agent config restricts catalogs; the model is
not restricted to the catalogs the browser reports.
