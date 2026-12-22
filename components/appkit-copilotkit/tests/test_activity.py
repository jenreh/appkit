"""What runs in the background, and what the user has not seen yet."""

import asyncio
from collections.abc import AsyncIterator

import httpx2
import pytest
from _copilotkit_test_support import run_body, sse_events
from ag_ui.core import RunAgentInput
from fastapi import FastAPI
from pydantic_ai import Agent
from pydantic_ai.conversation_store import InMemoryConversationStore
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel

from appkit_auth.fastapi import require_session
from appkit_auth.users import User
from appkit_copilotkit.backend.runtime import (
    AgentRegistration,
    AgentRegistry,
    ThreadActivity,
    ThreadStatus,
    create_copilotkit_router,
)

PREFIX = "/api/assistant/chat"
BASE = f"{PREFIX}/agent/default"
ALICE = User(id=1, user_id=1, name="Alice", is_verified=True, roles=["chat"])


def _user(text: str, message_id: str) -> dict:
    return {"id": message_id, "role": "user", "content": text}


def _input(thread_id: str = "t") -> RunAgentInput:
    body = run_body([_user("hi", "u1")]) | {"threadId": thread_id}
    return RunAgentInput.model_validate(body)


class TestThreadActivity:
    def test_a_finished_run_waits_to_be_seen(self) -> None:
        activity = ThreadActivity()
        run = activity.start(1, _input())
        assert activity.statuses(1) == {"t": ThreadStatus.RUNNING}
        activity.finish(1, run, failed=False)
        assert activity.statuses(1) == {"t": ThreadStatus.DONE}
        activity.mark_seen(1, "t")
        assert activity.statuses(1) == {}

    def test_looking_at_a_running_thread_keeps_it_running(self) -> None:
        activity = ThreadActivity()
        activity.start(1, _input())
        activity.mark_seen(1, "t")
        assert activity.statuses(1) == {"t": ThreadStatus.RUNNING}

    def test_a_replaced_run_does_not_end_the_new_one(self) -> None:
        activity = ThreadActivity()
        old = activity.start(1, _input())
        new = activity.start(1, _input())
        activity.finish(1, old, failed=True)
        assert activity.statuses(1) == {"t": ThreadStatus.RUNNING}
        activity.finish(1, new, failed=True)
        assert activity.statuses(1) == {"t": ThreadStatus.FAILED}

    def test_users_do_not_see_each_other(self) -> None:
        activity = ThreadActivity()
        activity.start(1, _input())
        assert activity.statuses(2) == {}
        assert activity.running(2) == []


class Chat:
    """The routes around a model that answers when it is told to."""

    def __init__(self) -> None:
        self.go_on = asyncio.Event()
        self.answering = asyncio.Semaphore(0)
        self.activity = ThreadActivity()
        agent = Agent(FunctionModel(stream_function=self._answer))
        agents = AgentRegistry()
        agents.register(AgentRegistration("default", agent))
        app = FastAPI()
        app.include_router(
            create_copilotkit_router(
                agents,
                prefix=PREFIX,
                conversation_store=InMemoryConversationStore(),
                required_role="chat",
                activity=self.activity,
            )
        )
        app.dependency_overrides[require_session] = lambda: ALICE
        transport = httpx2.ASGITransport(app=app)
        self.client = httpx2.AsyncClient(transport=transport, base_url="http://test")

    async def _answer(
        self, messages: list[ModelMessage], _info: AgentInfo
    ) -> AsyncIterator[str]:
        if "broken" in str(messages[-1]):
            raise RuntimeError("provider down")
        yield "Answer"
        if "slow" in str(messages[-1]):
            self.answering.release()
            await self.go_on.wait()

    async def ask(self, text: str, message_id: str, thread_id: str = "t") -> None:
        body = run_body([_user(text, message_id)]) | {"threadId": thread_id}
        response = await self.client.post(f"{BASE}/run", json=body)
        assert response.status_code == 200

    def ask_slowly(self, message_id: str, thread_id: str = "t") -> asyncio.Task[None]:
        return asyncio.create_task(self.ask("slow", message_id, thread_id))

    async def until_running(self, count: int) -> None:
        async with asyncio.timeout(5):
            for _ in range(count):
                await self.answering.acquire()

    async def rejoin(self) -> list[dict]:
        asyncio.get_running_loop().call_later(0.1, self.go_on.set)
        body = run_body([]) | {"threadId": "t"}
        response = await self.client.post(f"{BASE}/connect", json=body)
        return sse_events(response.text)


def _snapshot(events: list[dict]) -> list[tuple[str, str]]:
    (snapshot,) = [e for e in events if e["type"] == "MESSAGES_SNAPSHOT"]
    return [(m["role"], m["content"]) for m in snapshot["messages"]]


@pytest.fixture
async def chat() -> AsyncIterator[Chat]:
    chat = Chat()
    async with chat.client:
        yield chat


class TestParallelRuns:
    async def test_threads_run_side_by_side(self, chat: Chat) -> None:
        runs = [chat.ask_slowly("u1", "a"), chat.ask_slowly("u1", "b")]
        await chat.until_running(2)
        await chat.ask("broken", "u1", "c")
        assert chat.activity.statuses(1) == {
            "a": ThreadStatus.RUNNING,
            "b": ThreadStatus.RUNNING,
            "c": ThreadStatus.FAILED,
        }
        chat.go_on.set()
        await asyncio.gather(*runs)
        assert chat.activity.statuses(1)["a"] == ThreadStatus.DONE

    async def test_rejoining_shows_everything_before_the_answer(
        self, chat: Chat
    ) -> None:
        await chat.ask("first", "u1")
        run = chat.ask_slowly("u2")
        await chat.until_running(1)
        events = await chat.rejoin()
        await run
        assert [e["type"] for e in events[:3]] == [
            "RUN_STARTED",
            "MESSAGES_SNAPSHOT",
            "TEXT_MESSAGE_START",
        ]
        assert _snapshot(events) == [
            ("user", "first"),
            ("assistant", "Answer"),
            ("user", "slow"),
        ]
        assert events[-1]["type"] == "RUN_FINISHED"

    async def test_rejoining_an_edited_turn_hides_the_old_answer(
        self, chat: Chat
    ) -> None:
        await chat.ask("first", "u1")
        run = chat.ask_slowly("u1")
        await chat.until_running(1)
        assert _snapshot(await chat.rejoin()) == [("user", "slow")]
        await run
