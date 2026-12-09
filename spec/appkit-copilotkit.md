# Refined prompt: `appkit-copilotkit` (CopilotKit UI on Reflex, Python mini-runtime, pydantic-ai)

## Part A: Research findings (basis for the prompt)

Checked on 2026-12-07 against docs.copilotkit.ai, the npm registry and the published package sources.

### Facts that decide feasibility
- `@copilotkit/react-core` **1.91.0**. Peer deps: `react`/`react-dom` `^18 || ^19`, `zod >=3.25`, `maplibre-gl ^5` (peer only). Reflex 0.11 ships React **19.3.1** with Vite, so the versions fit.
- Everything current is in `@copilotkit/react-core/v2` (`CopilotKitProvider`, `CopilotChat`, `CopilotSidebar`, `CopilotPopup`, hooks). `@copilotkit/react-ui` is no longer needed. CSS: `@copilotkit/react-core/v2/styles.css` (maps to `dist/v2/index.css`, Tailwind 4 compiled). It is scoped to `[data-copilotkit]` and `cpk:` classes, so it does not clash with Mantine.
- CopilotKit officially supports a plain Vite SPA without Next.js. Only the runtime location differs, and `runtimeUrl` must be absolute when the runtime is on another origin.
- The official runtime (`@copilotkit/runtime`) is TypeScript. Its Python runtime (`copilotkit-intelligence-runtime`) **requires the paid Intelligence cloud**. The `copilotkit` PyPI package is agent-side only. So there is **no official Python runtime without Intelligence**. We must write our own.
- The runtime's wire contract is small (read from `dist/v2/runtime/handlers/*.mjs`):
  - `GET {base}/info` returns JSON: `{version, agents: {<id>: {name, description, className, capabilities?}}, audioFileTranscriptionEnabled, mode, threadEndpoints, suggestions, a2uiEnabled, ...}`
  - `POST {base}/agent/{agentId}/run` takes an AG-UI `RunAgentInput` (camelCase JSON) and returns an SSE stream of AG-UI events.
  - `POST {base}/agent/{agentId}/connect` reconnects. `POST {base}/agent/{agentId}/stop/{threadId}` stops a run.
  - Single-route mode (`POST {base}` with `{method, params, body}`) exists. The client detects the mode from `/info`, or you set `useSingleEndpoint`.
- pydantic-ai-slim **2.79.0**, extra `[ag-ui]` (pulls in `ag-ui-protocol` and `starlette`). `AGUIAdapter.dispatch_request(request, agent=..., deps=...)` returns a streaming Starlette response. `RunAgentInput.tools` (the frontend tools) becomes an `ExternalToolset`. `RunAgentInput.state` goes into `StateDeps[Model]`. A tool can return a `StateSnapshotEvent`. This is exactly the body of `/agent/{id}/run`.
- `ag-ui-protocol` **1.0.0**: `ag_ui.core` (`RunAgentInput`, event types) and `ag_ui.encoder.EventEncoder`.

### Works well as a thin Reflex wrapper
| CopilotKit piece | How |
|---|---|
| `CopilotKitProvider` | `NoSSRComponent` wrapper. Props are serializable: `runtimeUrl`, `agentId`, `headers` (static dict), `credentials`, `properties`, `useSingleEndpoint`, `enableInspector`, `showIntelligenceIndicator=false`. |
| `CopilotChat` / `CopilotSidebar` / `CopilotPopup` | Normal components. Props: `agentId`, `threadId`, `labels`, `className`, `isModalDefaultOpen`, `inputMode`, `attachments`. |
| Styles | Global CSS import through `add_imports` / custom code, like `MantineComponentBase._get_custom_code`. |
| Error and lifecycle events → Reflex | Provider `onError` and agent subscriber events go to typed `EventHandler[...]` props (pattern from `tiptap.py`). |
| Readable context (`useAgentContext`) | Hook-only component (pattern from `composer_key_handler.py`). A Reflex `Var` (state value) is passed as `value` and updates reactively. |
| Static suggestions (`useConfigureSuggestions`) | Hook-only component with a list of `{title, message}`. |
| Default tool-call card (`useDefaultRenderTool`) | Zero-arg hook, just switch it on. |

### Does not work as a plain prop (needs JS functions), but can be covered
| Gap | Why | Python-side / bridge solution |
|---|---|---|
| Runtime (`@copilotkit/runtime`) | Node/TS only. The Python one needs paid Intelligence. | **Python mini-runtime** in FastAPI: `/info`, `/agent/{id}/run` (pydantic-ai `AGUIAdapter`), `/connect`, `/stop`. |
| `useFrontendTool` / `frontendTools` `handler` | Must be a JS `async (args) => result`. Reflex events are fire-and-forget. | **Promise bridge** in the wrapper JSX. The handler stores `{resolve, reject}` under `toolCallId` and dispatches a Reflex event `on_tool_call(tool_call_id, name, args)`. The Python handler finishes with `rx.call_function`/`rx.call_script` that resolves the promise, with a timeout. Tools are declared in Python with a JSON Schema, which the JSX turns into a StandardSchema object. |
| Backend tools | — | Better default: plain pydantic-ai `@agent.tool` in Python. No bridge needed. |
| `useRenderTool` / `useHumanInTheLoop` `render` | Must return React nodes per call (args, status, result, respond). | (1) Generic JSX renderers driven by Python config (tool name → card template: title, fields, status badge; HITL → approve/reject buttons that call `respond`). (2) Mirror tool calls into Reflex state through an event prop and render them with `mn.*` outside the chat. Arbitrary per-tool Reflex components inside the chat are **out of scope** (too brittle). |
| Shared agent state (`useAgent` `state`/`setState`) | JS object owned by the client. | Python owns it. `StateDeps[Model]` in the agent, `STATE_SNAPSHOT` events, a wrapper event `on_state_change(state)` → Reflex state, and a `state` prop → `agent.setState`. |
| `headers` builder function, `messageFilter`, `openGenerativeUI.sandboxFunctions` | JS functions | Auth uses the Reflex session cookie (same origin, `credentials`). `messageFilter` is not honored for self-managed agents anyway. Sandbox functions are out of scope. |
| Threads, transcription, memories, Inspector learning, A2UI, Intelligence | Runtime or Intelligence features | Report them as off in `/info`. Thread persistence is a later follow-up. |

## Part B: Refined implementation prompt

## Task
Create a new workspace package `components/appkit-copilotkit` (import `appkit_copilotkit`) that wraps the CopilotKit v2 React UI (`@copilotkit/react-core@1.91.0`, `/v2`) as Reflex components. Put a Python "mini-runtime" behind it: a FastAPI router that speaks the CopilotKit runtime contract and runs pydantic-ai agents through `pydantic_ai.ui.ag_ui.AGUIAdapter`. There is no Node process at runtime. The package is production quality, is released with the other packages, and has a demo page in `app/`.

## Context
- Reflex 0.11.0 (lock), React 19.3.1, Vite. Package template: `components/appkit-imagecreator/pyproject.toml` (hatchling, workspace sources, coverage `fail_under = 80`, omit `components/*.py`, `pages.py`).
- Wrapper idioms to copy:
  - local JS module: `components/appkit-mantine/src/appkit_mantine/tiptap.py` + `tiptap_wrapper.js` (`NoSSRComponent`, `rx.asset(..., shared=True).importable_path`, `is_default`, `lib_dependencies`, typed `EventHandler[...]` props)
  - hook-only components: `components/appkit-assistant/src/appkit_assistant/components/composer_key_handler.py` (`add_imports`, `add_hooks`)
  - app-wide provider: `MantineComponentBase._get_app_wrap_components` in `components/appkit-mantine/src/appkit_mantine/base.py` (priority 44)
- REST wiring: `app/app.py` builds `api_app = FastAPI(...)`, `include_router(...)`, `rx.App(api_transformer=[api_app, add_session_guard, add_https_middleware])`. Routes are protected by `appkit_user/authentication/http_guard.py`. Do not add `CORSMiddleware` (comment in `app.py`).
- Skills to load before coding: `appkit-commons` (config, service registry, frontend_path rules), `appkit-user` (session guard, `require_session`), `reflex-state-and-architecture`, `python-coding`, `reflex-testing-state`, `appkit-mantine-reference` (demo page).
- Memory notes that apply:
  - backend REST URLs must **not** get the `frontend_path` prefix
  - the session cookie is percent-encoded (`http_guard._session_id`)
  - unknown props become CSS, so use `custom_attrs` for missing props
  - no `@rx.event` on plain mixins in Reflex 0.11
  - `on_mount` fires twice in dev (StrictMode)
  - run pytest as `pytest -c pyproject.toml components/<pkg>/tests`
- Wire contract (from `@copilotkit/runtime@1.91.0` `dist/v2/runtime/handlers/get-runtime-info.mjs`, `handle-run.mjs`, `sse/run.mjs`): see Part A.

## Requirements
1. **Package scaffold**:
   - `components/appkit-copilotkit` with `src/appkit_copilotkit/`, `py.typed`, `tests/`, README.
   - Dependencies: `appkit-commons`, `appkit-user`, `fastapi`, `reflex>=0.11.0`, `pydantic-ai-slim[ag-ui]>=2.79` (plus the provider extras the agents need), `ag-ui-protocol>=1.0`.
   - Register it in the root `pyproject.toml`: dependencies, workspace sources, `[[tool.bumpversion.files]]`, pytest `testpaths`, coverage `source`.
   - Add it to `Taskfile.dist.yml` and `.github/workflows/02_publish_to_pypi.yml` build/publish steps.
2. **Single version pin**: one constant (e.g. `COPILOTKIT_VERSION = "1.91.0"`) used for every `@copilotkit/*` `library`/`lib_dependencies` entry. Pin `@ag-ui/client` to the version react-core 1.91.0 depends on, and pin `zod`.
3. **Frontend components** (`appkit_copilotkit/components/`, one JS wrapper module `copilotkit_wrapper.jsx`, Python files ≤ 1000 lines):
   - `copilotkit_provider(...)` wraps `CopilotKitProvider`. Props: `runtime_url`, `agent_id`, `headers`, `credentials` (default `"include"`), `properties`, `use_single_endpoint` (default `False`), `enable_inspector` (default `False`), `show_intelligence_indicator` (default `False`). Event: `on_error(error: dict)`. It imports the v2 CSS once.
   - `runtime_url` defaults to the backend API URL plus the router prefix, resolved in JS from Reflex's backend URL helper (`getBackendURL` / env), **without** `frontend_path`.
   - `copilot_chat`, `copilot_sidebar`, `copilot_popup`. Props: `agent_id`, `thread_id`, `labels: dict`, `class_name`, `is_modal_default_open`, `input_mode`. They inherit layout/style props the usual Reflex way. Do not redeclare inherited props.
   - Hook-only components:
     - `agent_context(description, value: Var)` → `useAgentContext`
     - `chat_suggestions(suggestions: list[dict], available)` → `useConfigureSuggestions`
     - `default_tool_renderer()` → `useDefaultRenderTool`
     - `agent_state_sync(agent_id, state: Var[dict], on_state_change)` → `useAgent` with `OnStateChanged`, plus `agent.setState` when the prop changes. Guard against echo loops.
     - `run_events(on_run_started, on_run_finished, on_run_error)` → agent subscriber.
4. **Frontend tool bridge** (the main risk, build it first):
   - `frontend_tools(tools: list[FrontendToolSpec], on_tool_call)`. `FrontendToolSpec` is a Pydantic model: `name`, `description`, `parameters` (JSON Schema dict), `follow_up`.
   - The JSX turns each spec into a `ReactFrontendTool`. It converts JSON Schema to a StandardSchemaV1 (`~standard.validate` passthrough plus the JSON Schema CopilotKit needs to send in `RunAgentInput.tools`; check in the core source how it serializes `parameters`). Its `handler` returns a Promise kept in a module-level map keyed by `toolCallId`, and it dispatches `on_tool_call(tool_call_id, name, args)`.
   - A Python helper `resolve_tool_call(tool_call_id, result | error)` returns the Reflex event spec (`rx.call_function`) that settles the promise.
   - Timeout (configurable, default 60 s) rejects with an error result. Unknown ids are ignored.
5. **Generic renderers**:
   - `tool_renderers(renderers: list[ToolRenderSpec])` → `renderToolCalls`. JSX cards driven by config: title, which arg/result fields to show, status badge for `inProgress`/`executing`/`complete`.
   - `human_in_the_loop(specs: list[HitlSpec])` → `humanInTheLoop`, a JSX card with configurable buttons that call `respond(value)`. Optional `on_tool_call_rendered` event mirrors calls into Reflex state.
   - No arbitrary Reflex components inside the chat.
6. **Python mini-runtime** (`appkit_copilotkit/backend/runtime/`):
   - `create_copilotkit_router(registry, prefix="/api/copilotkit") -> APIRouter` with:
     - `GET /info`: same shape as `get-runtime-info.mjs`. `mode` = the non-Intelligence value used by `@copilotkit/runtime` (check it in source). `threadEndpoints` / `suggestions` / `a2uiEnabled` / `audioFileTranscriptionEnabled` all off.
     - `POST /agent/{agent_id}/run`: `AGUIAdapter.dispatch_request` with per-request deps (copy with `dataclasses.replace`). Unknown agent → 404 JSON in the runtime's error shape.
     - `POST /agent/{agent_id}/connect`: if the run is active, re-stream it, else an empty SSE stream ending with `RUN_FINISHED`.
     - `POST /agent/{agent_id}/stop/{thread_id}`: cancels the active run task.
     - SSE keep-alive comments, matching `sse-keep-alive.mjs`.
   - `AgentRegistry` (service registry pattern from appkit-commons) maps `agent_id` to a pydantic-ai `Agent`, an optional `StateDeps` model, display name and description.
   - `RunTracker` keyed by `(user_id, thread_id)` for connect/stop. In-memory, single worker. Document this limit.
   - Auth: every route needs a valid session (`require_session` / session guard). The user id goes into deps. A thread is only reachable by its owner.
   - Logging: `logger.debug`, no f-strings. Never log prompts or tool args at info level.
7. **Configuration**: Pydantic config section (YAML + env `__` override) for `enabled`, `prefix`, `default_agent_id`, `tool_timeout_s`, and the model per agent. Secrets come from existing appkit-commons secret handling (`SecretStr`).
8. **Demo**: `app/pages/examples/copilotkit_examples.py` with:
   - a sidebar chat
   - one backend tool (Python)
   - one frontend tool bridged to Reflex state (e.g. "set_theme_color" changes an `mn.*` component)
   - one HITL approval
   - `agent_context` fed by a Reflex var
   - shared state shown with `mn.*`
   Register the router in `app/app.py` next to `image_api_router`.

## Deliverables
- `components/appkit-copilotkit/` (pyproject, README, `src/appkit_copilotkit/{__init__,configuration}.py`, `components/*.py` + `copilotkit_wrapper.jsx`, `backend/runtime/{router,registry,run_tracker,info}.py`, `models.py`)
- Root `pyproject.toml`, `Taskfile.dist.yml`, publish workflow, `app/app.py`, demo page and nav entry updated.
- Tests (`components/appkit-copilotkit/tests/`):
  - `/info` shape snapshot
  - `/run` streams valid AG-UI events with a pydantic-ai `TestModel`/`FunctionModel` (no network)
  - frontend tool round trip: run 1 ends with a TOOL_CALL for a frontend tool, run 2 with the tool message produces text
  - stop/connect
  - auth rejection and cross-user thread denial
  - registry/config
  - Reflex state tests for the demo's tool handler and `resolve_tool_call`
- A memory entry: CopilotKit runtime contract, version pin, and the promise-bridge pattern.

## Success criteria
- `task sync`, `task lint`, `task format` (only changed `.py` files), and `uv run pytest -c pyproject.toml components/appkit-copilotkit/tests` are green, with coverage ≥ 80% on non-component code.
- `reflex run`: the demo page loads without console errors. `/info` is fetched once. Chat streams tokens. The backend tool card renders. The frontend tool changes Reflex state and the model gets the result. HITL approve/reject reaches the agent. Stop works. Logged out → 401 and the chat shows the `onError` toast.
- Verified in the browser pane with a screenshot. Network tab shows `/api/copilotkit/agent/<id>/run` as `text/event-stream`, with no `frontend_path` prefix.
- The package wheel builds with `uv build --package appkit-copilotkit`, and the JS wrapper is included.

## Out of scope
- Node runtime, Copilot Cloud / Intelligence, threads persistence, transcription, A2UI, OpenGenerativeUI sandbox, MCP-apps renderer, v1 API (`CopilotKit`, `useCopilotAction`, `CopilotTextarea`).
- Arbitrary Reflex components as in-chat tool renderers.
- Reusing appkit-assistant processors or DB threads (possible follow-up: an AG-UI adapter over `ProcessorBase` Chunks).
- Multi-worker run tracking (Redis) — note it as a follow-up.

## Spike results (2026-12-07)

The spike code is in `components/appkit-copilotkit`, plus `app/copilotkit_demo.py` (a scripted `FunctionModel`, no API keys) and `/examples/copilotkit`.

1. **End to end, cookies and CORS: works.**
   - In dev the frontend runs on :8080 and the backend on :3030.
   - The provider calls `http://localhost:3030/api/copilotkit/...` with `credentials: "include"`. The URL has no `frontend_path` (`/appkit`) prefix, which is correct.
   - The session cookie (`Path=/`, `SameSite=Lax`) is sent. Reflex's dev CORS (`cors_allowed_origins=["*"]` with `allow_credentials`) echoes the origin, preflights included. No extra CORS code is needed.
   - Logged out, `/info` returns 401. The provider's `onError` reports `runtime_info_fetch_failed` to Reflex state.
   - Checked in the browser:
     - streaming text
     - a backend tool
     - the frontend tool round trip into Reflex state
     - `useAgentContext` fed by a Reflex var
     - Stop: `POST /stop/{threadId}` returned `{"stopped": true}` and the stream ended early
   - In prod (`--single-port`), the frontend and backend share one origin.
2. **Tool parameter schemas: no zod needed.**
   - `@copilotkit/core` `createToolSchema` calls `schemaToJsonSchema()` from `@copilotkit/shared`. That function tries `schema["~standard"].jsonSchema.input({target: "draft-07"})` first.
   - The JSX wraps the Python JSON Schema in `{"~standard": {version: 1, vendor: "appkit", validate: v => ({value: v}), jsonSchema: {input, output}}}`.
   - CopilotKit removes every `additionalProperties` key before it sends the schema.
3. **Promise bridge and websocket reconnect:**
   - A tool call dispatched while the Reflex socket is down is queued by Reflex (`event_queue`). The main event loop calls `ensureSocketConnected()`, which reconnects, sends the event, and the promise resolves. This was tested by disconnecting the socket mid-call.
   - An outage longer than `timeoutMs` (default 60 s). Tested by blocking reconnects for about 60 s:
     - The promise rejects with `No result within 60000 ms`.
     - CopilotKit records the tool result `Error: ...` and emits `tool_handler_failed`. It does **not** start a follow-up run after a handler error (`@copilotkit/core` only follows up when `!handlerResult.error`), so the agent sees the error on the next user turn.
     - **Gap:** after the socket comes back, Reflex still sends the queued `on_tool_call` event. The handler then changes state late (the badge turned orange), even though the agent was told the call failed. The late `resolve` is ignored, because the id is unknown.
     - **Fix in the production build:**
       - Send a `deadline_ms` (epoch ms) with `on_tool_call`.
       - Add a Python helper `tool_call_expired(deadline_ms)` that handlers check before they change state.
       - Document that frontend tool handlers must be idempotent.
     - `on_error` events are also queued during the outage. They arrive after the reconnect.
4. **Contract drift:**
   - `tests/fixtures/ts_runtime_info_1.91.0.json` is captured from the real `@copilotkit/runtime@1.91.0` (`createCopilotRuntimeHandler`, one `HttpAgent`). A test pins our `/info` keys to it.
   - TS reply facts: `mode: "sse"`; unknown agent → 404 `{"error": "Agent not found", "message": "Agent '<id>' does not exist"}`; `/connect` on an unknown thread → empty SSE stream.
   - The TS runtime has telemetry on by default (`COPILOTKIT_TELEMETRY_DISABLED=true` turns it off).

**New findings:**
- pydantic-ai's `AGUIAdapter` **ignores `RunAgentInput.context`** (`useAgentContext`). The runtime now passes it as `instructions` (`context_instructions()` in `router.py`).
- pydantic-ai sends an empty `TEXT_MESSAGE_START`/`TEXT_MESSAGE_END` pair before tool calls. CopilotKit renders no empty bubble for it.
- Frontend tool calls show no card in the chat unless a renderer is registered. This is expected; `default_tool_renderer` / `tool_renderers` from the spec cover it.
- The demo page renders under `navbar_layout`. The session guard sits on the backend, so on the :8080 dev server the page shell loads logged out. Only the API calls fail.
- `uv sync` installed the new package before `src/` had files. The import failed until `uv sync --reinstall-package appkit-copilotkit`.

## Implementation (2026-12-07)

All requirements of Part B are built. Each was checked in the browser on `/examples/copilotkit`.

**Deadline fix for timed-out tool calls (spike gap 3):**
- `FrontendTools` sends a fourth argument, `deadline_ms = Date.now() + timeoutMs`, with `on_tool_call`.
- `tool_call_expired(deadline_ms, tolerance_ms=5000)` in `appkit_copilotkit` returns `True` once the deadline has clearly passed. The tolerance absorbs clock skew between browser and server. A missing deadline never counts as expired.
- Handlers check it first and return `None` for a late call. The docstring of `FrontendTools` says that handlers must be idempotent.

**Configuration (`appkit_copilotkit.configuration`):**
- `CopilotKitConfig` (`app.copilotkit` in YAML): `enabled`, `prefix`, `default_agent_id`, `tool_timeout_s`, `keep_alive_s`, and `agents`.
- Each `agents` entry (`CopilotKitAgentConfig`) has `model`, `api_key` (`SecretStr`, so `secret:` works), `instructions`, `description` and `display_name`. `register_configured_agents()` turns each entry into a plain pydantic-ai chat agent.
- `copilotkit_config()` returns the registered config, or the defaults when the app has none. Components read their defaults from it: the provider's `runtime_url` and `agent_id`, and the tool timeout.
- `agent_registry()` keeps one `AgentRegistry` in the service registry. `create_copilotkit_router()` uses it and the config when no arguments are given.

**Runtime:**
- Each `/run` starts a background task that drives the agent and publishes encoded SSE frames to an `ActiveRun`. The `/run` response is one subscriber of it.
- `/connect` reads `threadId` from the body. If that thread has an active run, it replays the frames sent so far and then follows the run live. Otherwise it returns an empty stream, as the TS runtime does. A foreign thread gets 403.
- The replay buffer holds at most 5000 frames. Past that, connect falls back to the empty stream, but live subscribers still get every frame.
- A run keeps going when the `/run` client disconnects. `/stop` cancels it. A new run on the same thread cancels the old one.
- Idle streams get `": keep-alive\n\n"` every `keep_alive_s` seconds.
- `RunTracker` forgets the least recently used idle threads past 10,000. Everything stays single process.

**Components (`appkit_copilotkit.components`):**
- `chat_suggestions`, `default_tool_renderer`, `agent_state_sync`, `run_events`, `tool_renderers` and `human_in_the_loop`, next to the provider, the chat components, `frontend_tools` and `agent_context`.
- `tool_renderers` and `human_in_the_loop` draw Mantine cards (`@mantine/core`) and mount the app's `MantineProvider` through the app wrap. Their specs are `ToolRenderSpec`, `HitlSpec` and `HitlOption`.
- `on_tool_call_rendered` fires once per status change with `{tool_call_id, name, status, args, result}`.
- `agent_state_sync` compares the JSON of the last state exchanged in either direction, so a change is never echoed back.
- `.pyi` stubs are generated (`scripts/make_pyi.py copilotkit`).

**Shared state:** `state_deps_factory(Model)` gives every run fresh `StateDeps`. A tool returns `with_state_snapshot(result, ctx.deps.state)` to send a `STATE_SNAPSHOT`.

**Demo:** sidebar chat with suggestions, a backend tool card (server time), the frontend tool (accent color), an approval before clearing the todo list, agent context from a Reflex var, and the todo list as shared state in both directions. A locally added todo can be completed by the agent.

**Release:** the package is in `Taskfile.dist.yml` (`release:publish`) and in `.github/workflows/02_publish_to_pypi.yml`. The wheel contains the JSX module and the stubs.

**Tests:** 70 package tests (99 % coverage) and 26 demo tests in `tests/app/test_copilotkit_demo.py`.

**Follow-ups:** multi-worker run tracking (Redis), thread persistence.

## Open risks to settle first (spike order) — all settled, see "Spike results"
1. Does `CopilotKitProvider` + Python `/info` + `/run` work end to end with `runtimeUrl` on the Reflex backend port in dev (cookies with `credentials: "include"`, and Reflex's built-in CORS for API routes)?
2. JSON Schema → StandardSchemaV1 conversion: confirm how `@copilotkit/core` serializes `parameters` into `RunAgentInput.tools`.
3. Promise bridge latency and behavior when the Reflex websocket reconnects mid-tool-call.
4. Contract drift: add a test fixture with the `/info` JSON captured from the TS runtime 1.91.0. Bump only together with `COPILOTKIT_VERSION`.
