# Plan: appkit-copilotkit as the foundation for chat applications

Status, 2026-12-22: steps 0 and 1 are implemented. Steps 2 to 4 are not.

## Goal

An app that wants a chat with threads, stop, reload, edit and tools should need only `appkit-copilotkit`. `appkit-copilotkit-assistant` keeps what belongs to the assistant product: the model admin, roles, skills, prompts, files and German texts.

This replaces the earlier rule that `appkit-copilotkit` stays bare-metal.

## Rules for every step

- Dependencies point one way: `appkit_copilotkit` never imports `appkit_assistant`. A test enforces this from step 1 on.
- The foundation sends codes and takes texts as props. Its default texts are English.
- Move files with `git mv` in one commit and change behaviour in the next, so that reviews show the real changes.
- No compatibility imports in the assistant package. It has not been released, so its paths may change.
- Each step ends green and can be released on its own.

Test baseline on 2026-12-22: `appkit-copilotkit` 271 passed; `appkit-copilotkit-assistant` 214 passed, 6 skipped.

## Step 0: Commit the current work

The assistant 2.0 work is uncommitted, and `components/appkit-copilotkit-assistant/` is not tracked at all. Commit it first. Otherwise `git mv` does not work and a mistake cannot be undone.

## Step 1: One run engine

### Moves

From `appkit_copilotkit_assistant/runtime/` to `appkit_copilotkit/backend/runtime/`:

| From | To |
| --- | --- |
| `options.py` | `options.py`, without `ChatAgent` |
| `adapter.py` | `adapter.py` |
| `agent_run.py` | `agent_run.py` |
| `activity.py` | `activity.py` |
| `direct_answers.py` | `direct_answers.py` |
| `history.py` | merged into the existing `history.py` |
| `router.py` | merged into the existing `router.py`, then deleted |

`chat/sources.py` moves to `appkit_copilotkit/sources.py`.

### API

`AgentRegistration` gets the optional fields of `ChatAgent`, which disappears:

```python
prepare_run: PrepareRun | None = None
mcp_app_handler: McpAppHandler | None = None
surface_action_handler: SurfaceActionHandler | None = None
expose_errors: bool = False
```

`create_copilotkit_router` gets two arguments, and `create_chat_router` disappears:

```python
activity: ThreadActivity | None = None
required_role: str | None = None
```

The assistant builds its own `AgentRegistry` with one agent and mounts a second router below `/api/assistant/chat`, as it does today.

### Decisions

- **`deps_factory` stays.** Without `prepare_run`, the run uses `RunOptions(deps=deps_factory(user))`. Setting both raises a `ValueError` when the agent is registered.
- **The store stays optional.** Without a store, `AgentRun` saves nothing, and `connect` works as today: it replays the active run or returns an empty stream.
- **Responses keep their shape.** Unknown agents (404), foreign threads (403) and unreadable `connect` bodies (empty stream) answer as the base router does now.
- **Surfaces keep their fallback.** The merged history still appends surfaces that no tool message places. The assistant's version drops them.
- **The replay buffer** grows from 5,000 to 50,000 frames for every agent, set in `RunTracker`.

### Behaviour that changes for existing agents

1. A stopped run keeps its partial answer, and a failed run keeps the question.
2. Rejoining a running thread shows the earlier messages first (with a store).
3. The browser gets an error code and a general text instead of `str(error)`. The example pages need `expose_errors=True` if they should still show the real text.
4. The request limit counts per turn. Today pydantic-ai's default of 50 requests applies to the stored usage of the whole thread. Measured on 2026-12-22 with the current router and one request per turn: turn 51 and every later turn fails with `RUN_ERROR`. Turn this into the first failing test.

`RunEvents` adds `code` to the `on_run_error` payload.

### Tests

- Move `test_agent_run.py` and `test_activity.py`. Both use `ChatAgent` and `create_chat_router`, so they need the new names.
- `test_active_run_is_replayed_instead` in `test_history.py` must now also expect the message snapshot. This is an intended change.
- New: stop, fail and rejoin with a plain `AgentRegistration`; a run without a store; `deps_factory` with shared state; rejoining while a frontend tool result is being processed; the import rule.

**Done when** both suites pass, the assistant has no `runtime/` folder, and the example chats and the assistant answer, stop and reload in the browser.

### Done differently

- `ThreadStore`, which loads a thread in one database session, was added to the assistant while this plan was written. It is now `SqlConversationStore.load`, so every app gets it.
- Only the two example agents that use a real model set `expose_errors=True`. The scripted ones cannot fail at a provider.

> On 2026-12-24 `appkit-copilotkit-assistant` was merged into `appkit-assistant`. Steps 2 to 4 use the new paths.

## Step 2: `ck.thread_chat`

### Moves

From `appkit_assistant/` to `appkit_copilotkit/`:

- `components/thread_chat.py` and the six `.jsx` files
- `ChatCommand`, `MessageAction` and `AttachmentSpec` into `models.py`
- `set_chat_input`, `insert_chat_text`, `remove_chat_turn` and `retry_last_turn` into `bridge.py`

The namespace gets `ck.thread_chat`. The package needs `streamdown` and lucide as browser dependencies.

### Decisions

- **One `useLatest`.** The copy in `chat_context.jsx` goes; the wrapper's stays.
- **Bridge name.** The wrapper assigns `window.__appkitCopilotkit` as a whole when it loads, which would delete functions a chat added before. The chat therefore uses its own object, `window.__appkitCopilotkitChat`.
- **Markdown fix for all chats.** `ck.chat`, `ck.sidebar` and `ck.popup` pass `messageView={{ assistantMessage: { markdownRenderer: Markdown } }}`. The installed 1.91 types and source accept this slot for all three.
- **Tool calls.** `thread_chat` registers its own default renderer, so a page must not add `ck.default_tool_renderer()` next to it. Document this.
- **Assistant styling stays there.** The `.appkit-model-search` rule moves from `thread_chat.jsx` to the assistant's toolbar.

### Tests

Move `test_thread_chat.py` and the asset check in `test_page.py`. In the browser, check edit, regenerate, `/` commands, upload, delete, and a long streamed paragraph in both `thread_chat` and `sidebar`. Asset paths change, so check a production build too, not only the dev server.

**Done when** the assistant has no `components/` folder and one example page uses `ck.thread_chat`.

## Step 3: Threads

### 3a. Service

New `appkit_copilotkit/backend/threads.py`:

```python
@dataclass(frozen=True)
class ThreadInfo:
    thread_id: str
    title: str
    updated_at: datetime
    metadata: dict[str, Any]


class ThreadService:
    def __init__(self, store: ConversationStore, agent_id: str) -> None: ...
    async def list(self, user_id) -> list[ThreadInfo]: ...
    async def load(self, user_id, thread_id) -> Conversation | None: ...
    async def record_run(self, user_id, thread_id, metadata) -> None: ...
    async def remove_turn(
        self, user_id, thread_id, turn_id, *, keep_question
    ) -> list[ModelMessage] | None: ...  # what is left; None: no such thread
    async def rewrite(self, user_id, conversation, messages) -> None: ...
    async def delete(self, user_id, thread_id) -> None: ...
```

It takes over `titles.py` and the generic part of `threads.py`.

- **Composition instead of hooks.** `AssistantThreads` holds a `ThreadService`, calls it, and then cleans up files and old copies. This is simpler than callbacks.
- **The runtime records threads itself.** `RunOptions` gets `thread_metadata`. After a saved run, `AgentRun` calls `record_run` before `on_finish`. Every agent with a store then has titled, listable threads without any code.
- **No data migration.** Metadata is stored below the agent id. The assistant's agent id and its current metadata key are both `assistant`, so existing threads stay valid. Threads of other agents appear in a list after their next run.

### 3b. Thread list component

`ck.thread_list(...)` takes `threads`, `open_id`, `loading`, `deleting_id`, `query`, `on_open`, `on_new`, `on_delete`, `on_search` and `labels`. It knows no state class. The assistant passes `ChatState` and its German texts.

### 3c. State mixin

A mixin with load, open, new, delete, search and the run watcher. Without it every app rewrites about 150 lines of `ChatState`.

Start with a small trial, because two things are uncertain in Reflex 0.12:

- whether the background event keeps its marker when it comes from a mixin;
- whether the session filter of `appkit-user` recognises the inherited handlers.

Build the example page as the second user of the mixin. If the trial fails, stop after 3b and document the pattern in the skill instead.

### Tests

Split the thread tests between the packages. New: titles and listing for a plain agent, two agents of one user that do not see each other's threads, and a foreign user. `test_states.py` must keep passing without changes to what it expects.

**Done when** an example page shows a working thread list with less than about 40 lines of its own code (3c), or with the documented pattern (3b only).

## Step 4: MCP as an extra

### Moves

`toolset.py`, `templates.py`, `app_pages.py` and `surfaces.py` from `chat/mcp/` to `appkit_copilotkit/mcp/`, installed with `appkit-copilotkit[mcp]` (`fastmcp`, `httpx2` and the `mcp` extra of pydantic-ai). `appkit_copilotkit/__init__.py` must not import it.

`access.py` stays in the assistant: database, roles, tokens and sign-in addresses.

### API

```python
@dataclass(frozen=True)
class McpServer:
    id: str
    name: str
    url: str
    headers: Mapping[str, str] = field(default_factory=dict, repr=False)
    signs_in: bool = False


McpServerResolver = Callable[[User, str], Awaitable[McpServer | None]]


def server_toolsets(servers: Sequence[McpServer]) -> list[AbstractToolset[Any]]: ...
def app_page_handler(resolve: McpServerResolver) -> McpAppHandler: ...
class ServerSurfaces:  # (threads: ThreadService, resolve: McpServerResolver)
```

### Decisions

- **The resolver is the security boundary.** Server ids come from the browser. The resolver must check the user's access on every call and return `None` otherwise. It raises `RunRejectedError("mcp_auth_required", server_id)` when a sign-in is missing.
- **Headers can hold tokens**, so they are left out of `repr`.
- **Ids become strings.** Stored surfaces hold numbers, so reading them converts with `str()`.
- **Template cache.** Its key uses the server id. Ids must be unique within an app; state this in the docstring.
- The sign-in card and `McpSignInState` stay in the assistant, because they depend on its OAuth callback page.

### Tests

Split `test_mcp.py`: the protocol, surfaces and page tests move and use a plain resolver; role, token and prompt tests stay. New: a resolver that refuses, a stored surface with a numeric id, and importing the package without the extra.

**Done when** the assistant's `chat/mcp/` contains only access code.

## Stays in the assistant

Provider adapters, `run_plan`, model and skill selection, toolbar, prompts, sign-in card, texts, CLI, thread and file migration, and `files/`. Files need pgvector and parsers for PDF and Office. They become a package of their own only when a second app needs them.

## After each step

- `task format`, `task lint`, `task test`; coverage of at least 80 %.
- `task pyi` for new components (steps 2 and 3).
- Update the README of both packages and the `skills/appkit-copilotkit` skill. `.claude/skills/appkit-copilotkit` links to it.
- The README of `appkit-copilotkit` refers to `spec/appkit-copilotkit.md`, which commit `7e922bce` deleted. Step 1 replaced the reference with a link to the runtime reference of the skill.

Release `appkit-copilotkit` as 0.6.0 with `feat!`, because error texts and `load_history_stream` change. Publish it before the assistant, and give the assistant a lower bound of `appkit-copilotkit>=0.6.0`. A search of the sibling projects in `~/Workspace/projekte` found no other user of the package.

## Order and size

| Step | Needs | Size | Main risk |
| --- | --- | --- | --- |
| 0 Commit | nothing | small | none |
| 1 Run engine | 0 | large | all example chats use the same router |
| 2 Chat component | 1, for error codes | medium | asset paths and Vite caching |
| 3a, 3b Threads | 1 | medium | conflicting saves |
| 3c Mixin | 3a, 3b | medium | Reflex mixins and the session filter |
| 4 MCP | 1, 3a | medium | access checks in the resolver |

Steps 2 and 3a are independent of each other. All of them should land before the assistant's first release.
