# Testing Reference

Three layers, all without a browser or an LLM:

1. **Agent + tools through the real router** (`TestClient`, scripted `FunctionModel`)
2. **Pure logic** (tool helpers, script parsing) as plain functions
3. **Reflex state handlers** (frontend tool handler, state sync) on a stub object

Run with `pytest tests`. In the project's `pyproject.toml`:

```toml
[tool.pytest.ini_options]
asyncio_mode = "auto"
pythonpath = ["."]   # so tests can import the app package
asyncio_default_fixture_loop_scope = "function"
```

Importing `appkit_user.authentication.templates` (pulled in by any page module that
uses `authenticated_page`) reads `AuthenticationConfiguration` from the service
registry and raises `KeyError` without it. Tests that import page modules need a
`conftest.py` that registers one first (see the `anonymous_client` fixture below).

## Scripted model (no API key)

A `FunctionModel` stream function decides per request: call a tool, or stream text.

```python
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel


def tool_call(name: str, **args: object) -> dict[int, DeltaToolCall]:
    return {0: DeltaToolCall(name=name, json_args=json.dumps(args))}


async def scripted(messages: list[ModelMessage], _info: AgentInfo):
    request = messages[-1]
    returns = [p for p in request.parts if isinstance(p, ToolReturnPart)]
    if returns:  # second step: answer with the result
        yield returns[-1].model_response_str()
        return
    text = next(
        p.content for p in request.parts if isinstance(p, UserPromptPart)
    ).lower()
    if text.startswith("add "):
        yield tool_call("add_todo", text=text[4:])
        return
    yield "Try 'add milk'."


agent = Agent(FunctionModel(stream_function=scripted), deps_type=StateDeps[TodoState])
```

`request.instructions` contains the agent context lines, handy for asserting
`ck.agent_context` arrives. In production, swap the model; the tools stay the same.
To test a real agent's tools without its LLM, use `agent.override(model=FunctionModel(...))`.

## Router end-to-end

```python
from fastapi import FastAPI
from fastapi.testclient import TestClient
from appkit_copilotkit.backend.runtime import AgentRegistry, create_copilotkit_router
from appkit_user.authentication.backend.models import User
from appkit_user.authentication.http_guard import require_session


@pytest.fixture
def client() -> Iterator[TestClient]:
    registry = AgentRegistry()  # not agent_registry(): keep tests isolated
    register_demo_agent(registry)
    app = FastAPI()
    app.include_router(create_copilotkit_router(registry, prefix="/api/copilotkit"))
    app.dependency_overrides[require_session] = lambda: User(
        id=1, name="Alice", is_verified=True
    )
    with TestClient(app) as test_client:
        yield test_client


def _events(client, messages, **extra) -> list[dict]:
    body = {
        "threadId": "t1",
        "runId": "r1",
        "state": {},
        "messages": messages,
        "tools": [],
        "context": [],
        "forwardedProps": {},
        **extra,
    }
    text = client.post("/api/copilotkit/agent/default/run", json=body).text
    return [
        json.loads(line.removeprefix("data: "))
        for line in text.splitlines()
        if line.startswith("data: ")
    ]


def _user(text: str) -> dict:
    return {"id": "m1", "role": "user", "content": text}


def test_add_todo_emits_snapshot(client):
    events = _events(client, [_user("add milk")], state={"todos": []})
    snapshots = [e["snapshot"] for e in events if e["type"] == "STATE_SNAPSHOT"]
    assert snapshots[-1] == {"todos": [{"text": "milk", "done": False}]}
```

Useful event types: `TEXT_MESSAGE_CONTENT` (`delta`), `TOOL_CALL_START`
(`toolCallId`, `toolCallName`), `STATE_SNAPSHOT` (`snapshot`), `RUN_FINISHED`,
`RUN_ERROR`. Text reply: `"".join(e["delta"] for e in events if e["type"] == "TEXT_MESSAGE_CONTENT")`.

### Not logged in → 401

Leave out the `dependency_overrides` so the real `require_session` runs. It reads the
session cookie name from `AuthenticationConfiguration` in the service registry, so
register one first (without it the guard raises `KeyError`, not 401):

```python
from appkit_commons.registry import service_registry
from appkit_user.configuration import AuthenticationConfiguration


@pytest.fixture
def anonymous_client() -> Iterator[TestClient]:
    registry = service_registry()
    saved = registry.snapshot()
    registry.register(
        AuthenticationConfiguration(
            server_url="http://localhost",
            server_port=8000,
            session_cookie_name="test_session",
        )
    )
    app = FastAPI()
    app.include_router(
        create_copilotkit_router(AgentRegistry(), prefix="/api/copilotkit")
    )
    with TestClient(app) as test_client:
        yield test_client
    registry.restore(saved)


def test_run_without_session(anonymous_client):
    body = {
        "threadId": "t1",
        "runId": "r1",
        "state": {},
        "messages": [_user("hi")],
        "tools": [],
        "context": [],
        "forwardedProps": {},
    }
    assert (
        anonymous_client.post(
            "/api/copilotkit/agent/default/run", json=body
        ).status_code
        == 401
    )
    assert anonymous_client.get("/api/copilotkit/info").status_code == 401
```

A user with `is_verified=False` (pending admin approval) gets 403, but only from the
real `require_session`: a `dependency_overrides` user skips that check. Test the 403
by patching `appkit_user.authentication.http_guard._VALIDATOR.validate` instead.

### Frontend tool / HITL round trip

Client tools must be in `tools` (as the browser sends them). Run 1 ends with the tool
call; run 2 sends the history plus the tool result:

```python
def _spec(spec) -> dict:
    return {
        "name": spec.name,
        "description": spec.description,
        "parameters": spec.parameters,
    }


def test_clear_after_approval(client):
    tools = [_spec(CONFIRM_CLEAR)]
    first = _events(client, [_user("clear")], tools=tools, state=STATE)
    call = next(e for e in first if e["type"] == "TOOL_CALL_START")
    history = [
        _user("clear"),
        {
            "id": "a1",
            "role": "assistant",
            "toolCalls": [
                {
                    "id": call["toolCallId"],
                    "type": "function",
                    "function": {
                        "name": call["toolCallName"],
                        "arguments": '{"message": "Sure?"}',
                    },
                }
            ],
        },
        {
            "id": "t1",
            "role": "tool",
            "toolCallId": call["toolCallId"],
            "content": "approved",
        },
    ]
    second = _events(client, history, tools=tools, state=STATE)
    assert [e["snapshot"] for e in second if e["type"] == "STATE_SNAPSHOT"][-1] == {
        "todos": []
    }
```

### External services in tools

Patch a client factory, not `httpx2` globally (the `TestClient` uses httpx2 too):

```python
# module: def routing_client() -> httpx2.AsyncClient: return httpx2.AsyncClient(timeout=8)
monkeypatch.setattr(
    route_planner,
    "routing_client",
    lambda: httpx2.AsyncClient(transport=httpx2.MockTransport(handler)),
)
```

### Calling a tool function directly

`@agent.tool` returns the original function, so edge cases can be tested directly:

```python
ctx = SimpleNamespace(deps=StateDeps(TripState()))
assert await plan_route(ctx, ["kiel"]) == "A route needs a start and a destination."
```

## Thread history with `SqlConversationStore`

Router tests that run on a `TestClient` drive the app in their own event loop, so
give the store a file-backed SQLite database with `NullPool` (a fresh connection per
session) instead of the shared in-memory `async_engine` fixture. The repo's helper is
`components/appkit-copilotkit/tests/_sql_store_support.py`:

```python
from _sql_store_support import make_sql_store


@pytest.fixture(params=["memory", "sql"])
def store(request, tmp_path):
    if request.param == "memory":
        return InMemoryConversationStore()
    return make_sql_store(tmp_path / "history.db")[0]  # (store, sync engine)
```

Parametrizing over both stores keeps `InMemoryConversationStore` as the reference
for the contract (`test_sql_store.py`). Build a message list once and compare to
that list: each `ModelResponse` gets its own timestamp, so two calls of the same
builder never compare equal.

## Reflex state handlers

`rx.State` needs a running app; test handlers unwrapped on a stub with the same
fields:

```python
_REAL = PageState.__dict__


def _handler(name: str):
    entry = _REAL[name]
    return entry.fn if hasattr(entry, "fn") else entry


class _Stub:
    _log = _REAL["_log"]  # copy private helpers the handlers use

    def __init__(self) -> None:
        self.bounds = DEFAULT_BOUNDS
        self.tool_log: list[str] = []


def _call_args(event) -> str:  # EventSpec.args keys are Vars
    return next(str(v) for k, v in dict(event.args).items() if str(k) == "function")


def test_show_place_resolves(state):
    event = _handler("handle_tool_call")(
        state, "c1", "show_place", {"place": "Wien"}, None
    )
    assert "resolve" in _call_args(event)


def test_expired_call_is_ignored(state):
    assert (
        _handler("handle_tool_call")(state, "c1", "show_place", {"place": "Wien"}, 0)
        is None
    )


def test_computed_agent_state(state):
    assert _REAL["agent_state"].fget(state) == {...}
```

Async generator handlers: `async for _ in _handler("remove_stop")(state, 1): pass`.

## Browser check (manual)

The page needs a login: sign in in the browser yourself, never type credentials from a
test. Verify: `/api/copilotkit/agent/<id>/run` is `text/event-stream` without the
`frontend_path` prefix, cards show `data-tool-status="complete"`, and the state handler
updated the page.
