"""Per-run options, access rules, unfinished runs and MCP App requests."""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

import pytest
from _copilotkit_test_support import make_agent, run_body, sse_events, wait_until_saved
from ag_ui.core import RunAgentInput
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic_ai import Agent, CancellationToken
from pydantic_ai.conversation_store import InMemoryConversationStore
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.messages import ModelMessage, ModelResponse, TextPart
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.ui.ag_ui import AGUIAdapter
from pydantic_ai.usage import RunUsage

from appkit_auth.fastapi import require_session
from appkit_auth.users import User
from appkit_copilotkit.backend.runtime import (
    AgentRegistration,
    AgentRegistry,
    McpAppRequest,
    RunOptions,
    RunOutcome,
    RunRejectedError,
    RunTracker,
    create_copilotkit_router,
    history_scope,
)
from appkit_copilotkit.backend.runtime.adapter import error_code
from appkit_copilotkit.backend.runtime.agent_run import AgentRun

PREFIX = "/api/assistant/chat"
BASE = f"{PREFIX}/agent/default"
ALICE = User(id=1, name="Alice", is_verified=True, roles=["chat"])


@dataclass
class Runtime:
    """The router around one agent, called as ``user``."""

    agent: AgentRegistration
    user: User = field(default_factory=lambda: ALICE)
    store: InMemoryConversationStore = field(default_factory=InMemoryConversationStore)
    tracker: RunTracker = field(default_factory=RunTracker)
    required_role: str = "chat"

    def client(self) -> TestClient:
        app = FastAPI()
        agents = AgentRegistry()
        agents.register(self.agent)
        app.include_router(
            create_copilotkit_router(
                agents,
                prefix=PREFIX,
                conversation_store=self.store,
                required_role=self.required_role,
                tracker=self.tracker,
            )
        )
        app.dependency_overrides[require_session] = lambda: self.user
        return TestClient(app)


def _user(text: str, message_id: str = "u1") -> dict:
    return {"id": message_id, "role": "user", "content": text}


def _text(events: list[dict]) -> str:
    return "".join(e["delta"] for e in events if e["type"] == "TEXT_MESSAGE_CONTENT")


def _run(client: TestClient, *messages: dict, **extra: object) -> list[dict]:
    response = client.post(f"{BASE}/run", json=run_body(list(messages), **extra))
    assert response.status_code == 200
    return sse_events(response.text)


def _restored(client: TestClient) -> list[tuple[str, str]]:
    response = client.post(f"{BASE}/connect", json=run_body([]))
    snapshot = next(
        e for e in sse_events(response.text) if e["type"] == "MESSAGES_SNAPSHOT"
    )
    return [(m["role"], m.get("content", "")) for m in snapshot["messages"]]


def _says(text: str) -> FunctionModel:
    async def stream(_m: list[ModelMessage], _i: AgentInfo) -> AsyncIterator[str]:
        yield text

    return FunctionModel(stream_function=stream)


class TestRunOptions:
    def test_options_select_the_model_and_instructions(self) -> None:
        async def prepare(user: User, run_input: RunAgentInput) -> RunOptions:
            wanted = run_input.forwarded_props["model"]
            return RunOptions(model=_says(f"{wanted} for {user.name}"))

        runtime = Runtime(
            AgentRegistration("default", make_agent(), prepare_run=prepare)
        )
        with runtime.client() as client:
            events = _run(client, _user("hi"), forwardedProps={"model": "m2"})
        assert _text(events) == "m2 for Alice"

    def test_instructions_join_the_page_context(self) -> None:
        async def prepare(_user: User, _input: RunAgentInput) -> RunOptions:
            return RunOptions(instructions="Be brief.")

        runtime = Runtime(
            AgentRegistration("default", make_agent(), prepare_run=prepare)
        )
        context = [{"description": "Page", "value": "home"}]
        with runtime.client() as client:
            text = _text(_run(client, _user("hi"), context=context))
        assert "Be brief." in text
        assert "Page: home" in text

    def test_rejection_reaches_the_client_as_a_coded_error(self) -> None:
        async def prepare(_user: User, _input: RunAgentInput) -> RunOptions:
            raise RunRejectedError("model_denied", "No access")

        runtime = Runtime(
            AgentRegistration("default", make_agent(), prepare_run=prepare)
        )
        with runtime.client() as client:
            events = _run(client, _user("hi"))
        assert [e["type"] for e in events] == ["RUN_STARTED", "RUN_ERROR"]
        assert (events[1]["code"], events[1]["message"]) == (
            "model_denied",
            "No access",
        )
        assert not runtime.tracker.is_running("thread-1")

    @pytest.mark.parametrize("fails_in", ["prepare", "model"])
    def test_hidden_errors_do_not_reach_the_client(self, fails_in: str) -> None:
        async def broken(_m: list[ModelMessage], _i: AgentInfo) -> AsyncIterator[str]:
            raise RuntimeError("host db.internal refused")
            yield ""

        async def prepare(_user: User, _input: RunAgentInput) -> RunOptions:
            if fails_in == "prepare":
                raise RuntimeError("host db.internal refused")
            return RunOptions(model=FunctionModel(stream_function=broken))

        runtime = Runtime(
            AgentRegistration("default", make_agent(), prepare_run=prepare)
        )
        with runtime.client() as client:
            events = _run(client, _user("hi"))
        assert events[-1]["type"] == "RUN_ERROR"
        assert events[-1]["code"] == "run_failed"
        assert "db.internal" not in str(events)

    def test_a_long_thread_keeps_working(self) -> None:
        """The request limit counts per turn, not over the whole thread."""
        runtime = Runtime(AgentRegistration("default", make_agent()))
        with runtime.client() as client:
            _run(client, _user("hi"))
            record = runtime.store._records["thread-1"]  # noqa: SLF001
            record.usage = RunUsage(requests=500)
            events = _run(client, _user("again", "u2"))
        assert events[-1]["type"] == "RUN_FINISHED"

    def test_a_restored_thread_says_that_nothing_ran(self) -> None:
        """Else the page would reload its thread list for every opened thread."""
        runtime = Runtime(AgentRegistration("default", make_agent()))
        with runtime.client() as client:
            ran = _run(client, _user("hi"))
            response = client.post(f"{BASE}/connect", json=run_body([]))
        restored = [e.get("name") for e in sse_events(response.text)]
        assert "appkit_restored" in restored
        assert "appkit_restored" not in [e.get("name") for e in ran]

    def test_requests_of_one_turn_are_limited(self) -> None:
        async def prepare(_user: User, _input: RunAgentInput) -> RunOptions:
            return RunOptions(max_requests=1)

        runtime = Runtime(
            AgentRegistration("default", make_agent(), prepare_run=prepare)
        )
        with runtime.client() as client:
            events = _run(client, _user("what time"))
        assert events[-1]["type"] == "RUN_ERROR"


class TestRequiredRole:
    @pytest.mark.parametrize("path", ["run", "connect", "stop/thread-1"])
    def test_a_missing_role_is_refused(self, path: str) -> None:
        runtime = Runtime(
            AgentRegistration("default", make_agent()), required_role="editor"
        )
        with runtime.client() as client:
            response = client.post(f"{BASE}/{path}", json=run_body([_user("hi")]))
            assert response.status_code == 403
            assert client.get(f"{PREFIX}/info").status_code == 403

    def test_the_role_grants_access(self) -> None:
        with Runtime(AgentRegistration("default", make_agent())).client() as client:
            assert _run(client, _user("hi"))[-1]["type"] == "RUN_FINISHED"
            assert "default" in client.get(f"{PREFIX}/info").json()["agents"]


class SlowModel:
    """Streams a first word, then waits until the run is stopped."""

    def __init__(self, tracker: RunTracker) -> None:
        self.tracker = tracker

    async def __call__(
        self, _messages: list[ModelMessage], _info: AgentInfo
    ) -> AsyncIterator[str]:
        yield "Partial"
        self.tracker.stop("thread-1", ALICE.user_id)
        await asyncio.sleep(0.05)
        yield " never"


class TestUnfinishedRuns:
    @pytest.fixture
    def outcomes(self) -> list[RunOutcome]:
        return []

    @pytest.fixture
    def runtime(self, outcomes: list[RunOutcome]) -> Runtime:
        tracker = RunTracker()

        async def failing(_m: list[ModelMessage], _i: AgentInfo) -> AsyncIterator[str]:
            raise RuntimeError("provider down")
            yield ""

        models = {
            "slow": FunctionModel(stream_function=SlowModel(tracker)),
            "failing": FunctionModel(stream_function=failing),
            "ok": _says("Answer"),
        }

        async def on_finish(outcome: RunOutcome) -> None:
            outcomes.append(outcome)

        async def prepare(_user: User, run_input: RunAgentInput) -> RunOptions:
            model = models[run_input.forwarded_props["model"]]
            return RunOptions(model=model, on_finish=on_finish)

        return Runtime(
            AgentRegistration("default", Agent(), prepare_run=prepare), tracker=tracker
        )

    def test_a_stopped_run_keeps_the_partial_answer(
        self, runtime: Runtime, outcomes: list[RunOutcome]
    ) -> None:
        with runtime.client() as client:
            _run(client, _user("hi"), forwardedProps={"model": "slow"})
            wait_until_saved(runtime.tracker)
            assert _restored(client) == [("user", "hi"), ("assistant", "Partial")]
            _run(client, _user("more", "u2"), forwardedProps={"model": "ok"})
            assert _restored(client)[-2:] == [
                ("user", "more"),
                ("assistant", "Answer"),
            ]
        assert [o.status for o in outcomes] == ["cancelled", "completed"]

    def test_a_failed_run_keeps_the_question_and_can_be_retried(
        self, runtime: Runtime, outcomes: list[RunOutcome]
    ) -> None:
        with runtime.client() as client:
            events = _run(client, _user("hi"), forwardedProps={"model": "failing"})
            assert events[-1]["type"] == "RUN_ERROR"
            wait_until_saved(runtime.tracker)
            assert _restored(client) == [("user", "hi")]
            _run(client, _user("hi"), forwardedProps={"model": "ok"})
            assert _restored(client) == [("user", "hi"), ("assistant", "Answer")]
        assert [o.status for o in outcomes] == ["failed", "completed"]

    def test_editing_a_message_replaces_the_turn(self, runtime: Runtime) -> None:
        with runtime.client() as client:
            _run(client, _user("hi"), forwardedProps={"model": "ok"})
            _run(client, _user("edited"), forwardedProps={"model": "ok"})
            assert _restored(client) == [("user", "edited"), ("assistant", "Answer")]

    async def test_a_replaced_run_is_saved_before_the_next_one_loads(self) -> None:
        """A second tab may start a run while the first still streams."""
        order: list[str] = []

        async def winding_down() -> None:
            await asyncio.sleep(0.02)
            order.append("saved")

        async def prepare(_user: User, _input: RunAgentInput) -> RunOptions:
            order.append("loaded")
            raise RunRejectedError("done", "done")

        agent = AgentRegistration("default", make_agent(), prepare_run=prepare)
        adapter = AGUIAdapter(
            agent=agent.agent,
            run_input=RunAgentInput.model_validate(run_body([_user("hi")])),
        )
        run = AgentRun(
            agent,
            adapter,
            ALICE,
            CancellationToken(),
            InMemoryConversationStore(),
            replaces=asyncio.create_task(winding_down()),
        )
        assert [frame async for frame in run.frames()]
        assert order == ["saved", "loaded"]

    def test_the_outcome_describes_the_run(
        self, runtime: Runtime, outcomes: list[RunOutcome]
    ) -> None:
        with runtime.client() as client:
            _run(client, _user("hi"), forwardedProps={"model": "ok"})
        outcome = outcomes[0]
        assert outcome.thread_id == "thread-1"
        assert isinstance(outcome.new_messages[-1], ModelResponse)
        assert outcome.new_messages[-1].parts == [TextPart("Answer")]
        assert outcome.usage.output_tokens > 0

    def test_a_failing_finish_hook_does_not_break_the_answer(self) -> None:
        async def on_finish(_outcome: RunOutcome) -> None:
            raise RuntimeError("tracking down")

        async def prepare(_user: User, _input: RunAgentInput) -> RunOptions:
            return RunOptions(model=_says("Answer"), on_finish=on_finish)

        runtime = Runtime(AgentRegistration("default", Agent(), prepare_run=prepare))
        with runtime.client() as client:
            events = _run(client, _user("hi"))
        assert events[-1]["type"] == "RUN_FINISHED"


class TestMcpAppRequests:
    PROXIED = {
        "serverId": "7",
        "serverHash": "7",
        "method": "resources/read",
        "params": {"uri": "ui://x"},
    }

    def test_the_handler_answers_without_an_agent_run(self) -> None:
        seen: list[tuple[int, McpAppRequest]] = []

        async def handle(user: User, request: McpAppRequest) -> dict:
            seen.append((user.user_id, request))
            return {"contents": []}

        runtime = Runtime(
            AgentRegistration("default", make_agent(), mcp_app_handler=handle)
        )
        with runtime.client() as client:
            events = _run(client, forwardedProps={"__proxiedMCPRequest": self.PROXIED})
        assert [e["type"] for e in events] == ["RUN_STARTED", "RUN_FINISHED"]
        assert events[1]["result"] == {"contents": []}
        assert seen == [
            (
                1,
                McpAppRequest("thread-1", "7", "resources/read", {"uri": "ui://x"}),
            )
        ]
        assert (
            asyncio.run(runtime.store.load("thread-1", scope=history_scope(1))) is None
        )

    @pytest.mark.parametrize(
        ("handled", "proxied"),
        [
            (False, PROXIED),
            (True, {**PROXIED, "method": "tools/list"}),
            (True, {**PROXIED, "serverId": None}),
            (True, "nonsense"),
        ],
    )
    def test_invalid_requests_are_refused(self, handled: bool, proxied: object) -> None:
        async def handle(_user: User, _request: McpAppRequest) -> dict:
            raise AssertionError("must not be called")

        runtime = Runtime(
            AgentRegistration(
                "default", make_agent(), mcp_app_handler=handle if handled else None
            )
        )
        with runtime.client() as client:
            events = _run(client, forwardedProps={"__proxiedMCPRequest": proxied})
        assert events[-1]["type"] == "RUN_ERROR"

    def test_a_foreign_thread_is_refused(self) -> None:
        async def handle(_user: User, _request: McpAppRequest) -> dict:
            return {}

        runtime = Runtime(
            AgentRegistration("default", make_agent(), mcp_app_handler=handle)
        )
        runtime.tracker.claim("thread-1", 99)
        with runtime.client() as client:
            response = client.post(
                f"{BASE}/run",
                json=run_body([], forwardedProps={"__proxiedMCPRequest": self.PROXIED}),
            )
        assert response.status_code == 403


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (ModelHTTPError(503, "m"), "model_overloaded"),
        (ModelHTTPError(429, "m"), "model_rate_limited"),
        (ModelHTTPError(400, "m", body="503"), "run_failed"),
        (ValueError("503"), "run_failed"),
        (RunRejectedError("refused", "no"), "refused"),
    ],
)
def test_failures_get_a_code(error: Exception, code: str) -> None:
    assert error_code(error) == code
