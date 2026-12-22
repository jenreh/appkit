# appkit-copilotkit

This package wraps the CopilotKit v2 React UI (`@copilotkit/react-core/v2`, pinned to 1.91.0) as Reflex components. It also has a Python runtime for the CopilotKit wire contract (`/info`, `/agent/{id}/run`, `/connect`, `/stop`), so no Node server is needed. The runtime runs pydantic-ai agents through the AG-UI adapter.

## Backend

Register agents and mount the router on the app's FastAPI instance:

```python
from pydantic_ai import Agent

from appkit_copilotkit.backend.runtime import (
    AgentRegistration,
    agent_registry,
    create_copilotkit_router,
)

registry = agent_registry()
registry.register(
    AgentRegistration(agent_id="default", agent=Agent("openai:gpt-5-mini"))
)
api_app.include_router(create_copilotkit_router(registry))
```

Every route needs a valid session. A thread can only be used by the user who started it.

Agents can also come from configuration. Call `register_configured_agents(registry, copilotkit_config())` for these:

```yaml
app:
  copilotkit:
    prefix: /api/copilotkit
    tool_timeout_s: 60
    conversation_store: database  # none | memory | database
    agents:
      assistant:
        model: openai:gpt-5-mini
        api_key: secret:openai-api-key
        instructions: You are a helpful assistant.
```

For shared state, give the registration `deps_factory=state_deps_factory(MyState)`. Tools that change the state return `with_state_snapshot(result, ctx.deps.state)`.

## Frontend

```python
from appkit_copilotkit import HitlSpec, ToolRenderSpec, copilotkit as ck

ck(
    ck.frontend_tools([SET_COLOR], on_tool_call=MyState.handle_tool_call),
    ck.agent_context(description="Current note", value=MyState.note),
    ck.agent_state_sync(state=MyState.agent_state, on_state_change=MyState.set_state),
    ck.tool_renderers([ToolRenderSpec(name="get_time", title="Server time")]),
    ck.human_in_the_loop([HitlSpec(name="confirm_delete", message_field="message")]),
    ck.sidebar(),
)
```

To answer with a card, a backend tool builds it from `mn.*` components and returns `card_payload(mn.card(...), summary="...")`; the page adds `ck.card_renderers([CardRenderSpec(name="show_card")])`. The browser draws the same Mantine components inside the chat message: every `mn.*` component (core, charts, dates, maps, ...), lucide icons and plain HTML; it loads each library with `import()` when a card first needs it. Cards are data: literal props only, no state vars or event handlers (`CardError`). Inputs with a `name` are collected, and a button with `custom_attrs=card_action("submit", "Booking")` sends their values (or `card_action("message", "...")` a fixed text) to the agent as the next user message; the card then locks, also after a reload.

For cards designed by the model, give the agent `generative_ui_toolset()` (or `generative_ui: true` in its config) and register `CardRenderSpec(name=GENERATIVE_UI_TOOL)`. The model writes a JSON `UINode` tree that names `mn.*` components; the server builds it with the real components and answers a bad spec with a precise `ModelRetry`.

A frontend tool handler gets `(tool_call_id, name, args, deadline_ms)`. It returns `resolve_tool_call(...)` or `reject_tool_call(...)`. Check `tool_call_expired(deadline_ms)` first: an event that waited for a socket reconnect can arrive after the browser gave up on the call. Keep handlers idempotent.

A chat shows a placeholder while it connects. It opens at its last message without scrolling there; only new messages scroll. A thread that was already open on this page shows its last messages at once, and the server's version replaces them. Put the provider into `ck.loading_frame(...)` to also cover the time before the chat's code is loaded.

`ck.thread_preload(agent_id=..., thread_ids=[...])` loads threads before the user opens them, so that they show at once. Put it outside of tabs. It also loads the thread of any element with a `data-preload-thread` attribute under the pointer. `is_new=True` marks threads that have no messages yet.

## Runs

`AgentRegistration(prepare_run=...)` chooses the model, tools, instructions and limits of each run, and can refuse it with `RunRejectedError(code, message)`. Use `deps_factory` instead if only the deps differ.

A failed run sends an error code and a general text to the browser. The real error is in the server log; `expose_errors=True` on the registration sends it to the browser too. One turn may make 50 model requests (`RunOptions.max_requests`).

`create_copilotkit_router` also takes `required_role`, which closes all routes to users without that role, and `activity`, a `ThreadActivity` that tells a page which threads are running.

## Threads

Pass a pydantic-ai `ConversationStore` as `create_copilotkit_router(..., conversation_store=...)` to keep each thread on the server, scoped per user. A chat that mounts again with the same `thread_id` gets its history back on `/connect`, cards included. A stopped run keeps its partial answer, and a failed run keeps the question. `conversation_store(config)` builds the store that `conversation_store` in the config names: `memory` (`InMemoryConversationStore`, the default, lost on restart), `database` (`SqlConversationStore`, kept in the app database) or `none`.

`SqlConversationStore` keeps threads in the tables `copilotkit_conversations` and `copilotkit_conversation_entries`; create them with an Alembic migration (the repository has one, `2026_12_09_add_copilotkit_conversations.py`). Message contents, titles, metadata and pending tool calls are encrypted with the database `encryption_key`. Deleting a thread also deletes the messages no other thread shares.

## Limits

Run tracking is in memory and single process. The [runtime reference](https://github.com/jenreh/appkit/blob/main/skills/appkit-copilotkit/references/runtime.md) describes the wire contract.
