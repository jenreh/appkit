"""The browser learns of the end of a run before the thread is stored."""

import asyncio
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from typing import Any

import httpx2
import pytest
from _copilotkit_test_support import run_body, sse_events
from fastapi import FastAPI
from pydantic_ai import Agent
from pydantic_ai.conversation import Conversation
from pydantic_ai.conversation_store import InMemoryConversationStore
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel

from appkit_auth.fastapi import require_session
from appkit_auth.users import User
from appkit_copilotkit.backend.runtime import (
    AgentRegistration,
    AgentRegistry,
    RunTracker,
    create_copilotkit_router,
)

BASE = "/api/copilotkit/agent/default"
ALICE = User(id=1, name="Alice", is_verified=True)


class SlowStore(InMemoryConversationStore):
    """Like a database far away: saves only once ``go_on`` is set."""

    def __init__(self) -> None:
        super().__init__()
        self.go_on = asyncio.Event()

    async def save(self, conversation: Conversation, **options: Any) -> Any:
        await self.go_on.wait()
        return await super().save(conversation, **options)


@dataclass
class Chat:
    store: SlowStore = field(default_factory=SlowStore)
    tracker: RunTracker = field(default_factory=RunTracker)

    def __post_init__(self) -> None:
        agents = AgentRegistry()
        agent = Agent(FunctionModel(stream_function=self._answer))
        agents.register(AgentRegistration("default", agent))
        app = FastAPI()
        app.include_router(
            create_copilotkit_router(
                agents, tracker=self.tracker, conversation_store=self.store
            )
        )
        app.dependency_overrides[require_session] = lambda: ALICE
        transport = httpx2.ASGITransport(app=app)
        self.client = httpx2.AsyncClient(transport=transport, base_url="http://test")

    async def _answer(
        self, messages: list[ModelMessage], _info: AgentInfo
    ) -> AsyncIterator[str]:
        question = str(messages[-1])
        if "fail" in question:
            raise RuntimeError("provider down")
        yield "Partial" if "stop" in question else f"Saw {len(messages)} messages"
        if "stop" in question:
            self.tracker.stop("thread-1", ALICE.user_id)
            await asyncio.sleep(0.05)
            yield " never"

    async def post(self, path: str, *messages: dict) -> list[dict]:
        async with asyncio.timeout(3):
            body = run_body(list(messages))
            response = await self.client.post(f"{BASE}/{path}", json=body)
        return sse_events(response.text)


def _user(text: str, message_id: str) -> dict:
    return {"id": message_id, "role": "user", "content": text}


def _text(events: list[dict]) -> str:
    return "".join(e["delta"] for e in events if e["type"] == "TEXT_MESSAGE_CONTENT")


@pytest.fixture
async def chat() -> AsyncIterator[Chat]:
    chat = Chat()
    async with chat.client:
        yield chat


@pytest.mark.parametrize(
    ("question", "end"), [("stop", "RUN_FINISHED"), ("fail", "RUN_ERROR")]
)
async def test_the_end_does_not_wait_for_the_store(
    chat: Chat, question: str, end: str
) -> None:
    events = await chat.post("run", _user(question, "u1"))
    assert events[-1]["type"] == end
    assert chat.tracker.is_running("thread-1")
    chat.store.go_on.set()


async def test_a_reload_meanwhile_shows_the_partial_answer(chat: Chat) -> None:
    await chat.post("run", _user("stop", "u1"))
    events = await chat.post("connect")
    snapshot = next(e for e in events if e["type"] == "MESSAGES_SNAPSHOT")
    assert [m["content"] for m in snapshot["messages"]] == ["stop"]
    assert _text(events) == "Partial"
    chat.store.go_on.set()


async def test_the_next_question_waits_until_the_thread_is_stored(chat: Chat) -> None:
    await chat.post("run", _user("stop", "u1"))
    asyncio.get_running_loop().call_later(0.1, chat.store.go_on.set)
    # Question, partial answer and the new question.
    assert _text(await chat.post("run", _user("next", "u2"))) == "Saw 3 messages"
