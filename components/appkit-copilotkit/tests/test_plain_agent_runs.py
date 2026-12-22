"""What every registered agent gets from the runtime without options of its own."""

import ast
import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import httpx2
import pytest
from _copilotkit_test_support import (
    FRONTEND_TOOL,
    make_agent,
    run_body,
    sse_events,
    wait_until_saved,
)
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel
from pydantic_ai import Agent, RunContext
from pydantic_ai.conversation_store import ConversationStore, InMemoryConversationStore
from pydantic_ai.messages import ModelMessage, ModelRequest, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel
from pydantic_ai.ui import StateDeps

import appkit_copilotkit
from appkit_auth.fastapi import require_session
from appkit_auth.users import User
from appkit_copilotkit.backend.runtime import (
    AgentRegistration,
    AgentRegistry,
    RunOptions,
    RunTracker,
    create_copilotkit_router,
    state_deps_factory,
)

BASE = "/api/copilotkit/agent/default"
ALICE = User(id=1, name="Alice", is_verified=True)


def _app(
    registration: AgentRegistration,
    store: ConversationStore | None = None,
    tracker: RunTracker | None = None,
) -> FastAPI:
    agents = AgentRegistry()
    agents.register(registration)
    app = FastAPI()
    app.include_router(
        create_copilotkit_router(agents, tracker=tracker, conversation_store=store)
    )
    app.dependency_overrides[require_session] = lambda: ALICE
    return app


def _user(text: str, message_id: str = "u1") -> dict:
    return {"id": message_id, "role": "user", "content": text}


def _run(client: TestClient, *messages: dict, **extra: object) -> list[dict]:
    response = client.post(f"{BASE}/run", json=run_body(list(messages), **extra))
    assert response.status_code == 200
    return sse_events(response.text)


def _restored(client: TestClient) -> list[tuple[str, str]]:
    events = sse_events(client.post(f"{BASE}/connect", json=run_body([])).text)
    snapshot = next(e for e in events if e["type"] == "MESSAGES_SNAPSHOT")
    return [(m["role"], m.get("content", "")) for m in snapshot["messages"]]


def _failing() -> Agent[None, str]:
    async def stream(_m: list[ModelMessage], _i: AgentInfo) -> AsyncIterator[str]:
        raise RuntimeError("host db.internal refused")
        yield ""

    return Agent(FunctionModel(stream_function=stream))


def test_a_thread_can_have_more_than_fifty_turns() -> None:
    """The request limit counts per turn, not over the whole thread."""
    app = _app(AgentRegistration("default", make_agent()), InMemoryConversationStore())
    with TestClient(app) as client:
        ends = [_run(client, _user("hi", f"u{n}"))[-1]["type"] for n in range(52)]
    assert set(ends) == {"RUN_FINISHED"}


@pytest.mark.parametrize("stored", [True, False])
def test_a_stopped_run_ends_cleanly(stored: bool) -> None:
    tracker = RunTracker()

    async def stream(_m: list[ModelMessage], _i: AgentInfo) -> AsyncIterator[str]:
        yield "Partial"
        tracker.stop("thread-1", ALICE.user_id)
        await asyncio.sleep(0.05)
        yield " never"

    agent: Agent[None, str] = Agent(FunctionModel(stream_function=stream))
    store = InMemoryConversationStore() if stored else None
    with TestClient(
        _app(AgentRegistration("default", agent), store, tracker)
    ) as client:
        _run(client, _user("hi"))
        wait_until_saved(tracker)
        if stored:
            assert _restored(client) == [("user", "hi"), ("assistant", "Partial")]


def test_a_failed_run_keeps_the_question() -> None:
    tracker = RunTracker()
    registration = AgentRegistration("default", _failing())
    app = _app(registration, InMemoryConversationStore(), tracker)
    with TestClient(app) as client:
        _run(client, _user("hi"))
        wait_until_saved(tracker)
        assert _restored(client) == [("user", "hi")]


@pytest.mark.parametrize("exposed", [True, False])
@pytest.mark.parametrize("stored", [True, False])
def test_error_texts_are_sent_only_on_request(exposed: bool, stored: bool) -> None:
    registration = AgentRegistration("default", _failing(), expose_errors=exposed)
    store = InMemoryConversationStore() if stored else None
    with TestClient(_app(registration, store)) as client:
        error = _run(client, _user("hi"))[-1]
    assert (error["type"], error["code"]) == ("RUN_ERROR", "run_failed")
    assert ("db.internal" in error["message"]) is exposed


def test_a_run_without_a_store_answers() -> None:
    with TestClient(_app(AgentRegistration("default", make_agent()))) as client:
        assert _run(client, _user("what time"))[-1]["type"] == "RUN_FINISHED"
        assert client.post(f"{BASE}/connect", json=run_body([])).text == ""


class Counter(BaseModel):
    count: int = 0


def test_deps_factory_receives_the_shared_state() -> None:
    async def stream(
        messages: list[ModelMessage], _info: AgentInfo
    ) -> AsyncIterator[str | dict[int, DeltaToolCall]]:
        request = messages[-1]
        assert isinstance(request, ModelRequest)
        returns = [p for p in request.parts if isinstance(p, ToolReturnPart)]
        if returns:
            yield f"count={returns[-1].content}"
        else:
            yield {0: DeltaToolCall(name="count", json_args="{}")}

    agent = Agent(FunctionModel(stream_function=stream), deps_type=StateDeps[Counter])

    @agent.tool
    def count(ctx: RunContext[StateDeps[Counter]]) -> int:
        return ctx.deps.state.count

    registration = AgentRegistration(
        "default", agent, deps_factory=state_deps_factory(Counter)
    )
    with TestClient(_app(registration)) as client:
        events = _run(client, _user("hi"), state={"count": 7})
    text = "".join(e["delta"] for e in events if e["type"] == "TEXT_MESSAGE_CONTENT")
    assert text == "count=7"


def test_a_failing_deps_factory_is_reported() -> None:
    def broken(_user: User) -> None:
        raise RuntimeError("no deps")

    tracker = RunTracker()
    registration = AgentRegistration("default", make_agent(), deps_factory=broken)
    with TestClient(_app(registration, tracker=tracker)) as client:
        assert _run(client, _user("hi"))[-1]["type"] == "RUN_ERROR"
    assert not tracker.is_running("thread-1")


def test_deps_come_from_one_place_only() -> None:
    async def prepare(_user: User, _input: object) -> RunOptions:
        return RunOptions()

    with pytest.raises(ValueError, match="deps_factory"):
        AgentRegistration(
            "default",
            make_agent(),
            deps_factory=lambda _user: None,
            prepare_run=prepare,
        )


async def test_rejoining_while_a_frontend_tool_result_is_processed() -> None:
    go_on, processing = asyncio.Event(), asyncio.Event()

    async def stream(
        messages: list[ModelMessage], _info: AgentInfo
    ) -> AsyncIterator[str | dict[int, DeltaToolCall]]:
        if "ToolReturnPart" not in str(messages[-1]):
            yield {0: DeltaToolCall(name="set_color", json_args='{"color": "red"}')}
            return
        yield "Done"
        processing.set()
        await go_on.wait()

    agent: Agent[None, str] = Agent(FunctionModel(stream_function=stream))
    app = _app(AgentRegistration("default", agent), InMemoryConversationStore())
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=app), base_url="http://test"
    ) as client:
        body = run_body([_user("color")], tools=[FRONTEND_TOOL])
        first = sse_events((await client.post(f"{BASE}/run", json=body)).text)
        call_id = next(e for e in first if e["type"] == "TOOL_CALL_START")["toolCallId"]
        result = {"id": "t1", "role": "tool", "toolCallId": call_id, "content": "ok"}
        body = run_body([result], tools=[FRONTEND_TOOL])
        run = asyncio.create_task(client.post(f"{BASE}/run", json=body))
        async with asyncio.timeout(5):
            await processing.wait()
        asyncio.get_running_loop().call_later(0.1, go_on.set)
        events = sse_events((await client.post(f"{BASE}/connect", json=body)).text)
        await run

    snapshot = next(e for e in events if e["type"] == "MESSAGES_SNAPSHOT")
    shown = snapshot["messages"]
    assert [m["role"] for m in shown][:2] == ["user", "assistant"]
    assert shown[1]["toolCalls"][0]["id"] == call_id
    assert events[-1]["type"] == "RUN_FINISHED"


def test_the_foundation_does_not_know_the_assistant() -> None:
    root = Path(appkit_copilotkit.__file__).parent
    imported = {
        name
        for path in root.rglob("*.py")
        for node in ast.walk(ast.parse(path.read_text()))
        for name in (
            [alias.name for alias in node.names]
            if isinstance(node, ast.Import)
            else [node.module or ""]
            if isinstance(node, ast.ImportFrom)
            else []
        )
    }
    packages = {name.split(".")[0] for name in imported}
    assert not packages & {"appkit_assistant", "appkit_copilotkit_assistant"}
