"""The assistant end to end: admin tables, chat route, conversation store."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import httpx2
import pytest
from _assistant_test_support import make_files, run_body, sse_events
from _documents import PNG
from fastapi import FastAPI
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel

from appkit_assistant.backend.database.models import AssistantAIModel, Skill
from appkit_assistant.roles import ASSISTANT_USER_ROLE, ASSISTANT_WEB_SEARCH_ROLE
from appkit_auth.fastapi import require_session
from appkit_auth.users import User
from appkit_commons.database.session import get_asyncdb_session
from appkit_copilotkit.backend.runtime import (
    AgentRegistry,
    RunRejectedError,
    create_copilotkit_router,
    history_scope,
)
from appkit_copilotkit.backend.runtime.sql_store import SqlConversationStore
from appkit_copilotkit_assistant.chat import agent as agent_module
from appkit_copilotkit_assistant.chat.agent import assistant_agent
from appkit_copilotkit_assistant.chat.models import (
    ChatModel,
    available_models,
    default_model,
)
from appkit_copilotkit_assistant.chat.run_plan import (
    active_skills,
    plan_run,
    usable_skills,
)
from appkit_copilotkit_assistant.chat.selection import RunSelection
from appkit_copilotkit_assistant.chat.threads import AssistantThreads
from appkit_copilotkit_assistant.chat.usage import RunUsageReport
from appkit_copilotkit_assistant.files.api import FILES_PREFIX
from appkit_copilotkit_assistant.files.service import StoredFile

pytestmark = pytest.mark.usefixtures("database")

PREFIX = "/api/assistant/chat"
ALICE = User(id=1, name="Alice", is_verified=True, roles=[ASSISTANT_USER_ROLE.name])
BOB = User(id=2, name="Bob", is_verified=True, roles=[ASSISTANT_USER_ROLE.name])


async def add_model(model_id: str = "m1", **values: Any) -> None:
    defaults = {"text": model_id, "model": model_id, "processor_type": "openai"}
    defaults |= {"active": True, "api_key": "key"}
    async with get_asyncdb_session() as session:
        session.add(AssistantAIModel(model_id=model_id, **(defaults | values)))


@pytest.fixture(autouse=True)
def system_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    async def prompt() -> str:
        return "Be kind. {mcp_prompts}"

    monkeypatch.setattr(
        "appkit_assistant.backend.services.system_prompt_builder.get_system_prompt",
        prompt,
    )


@pytest.fixture
def scripted_model(monkeypatch: pytest.MonkeyPatch) -> list[AgentInfo]:
    """Replaces the provider client; returns what the model was asked with."""
    seen: list[AgentInfo] = []

    async def answer(
        messages: list[ModelMessage], info: AgentInfo
    ) -> AsyncIterator[str]:
        seen.append(info)
        yield f"answer {len(messages)}"

    model = FunctionModel(stream_function=answer)
    monkeypatch.setattr(agent_module, "language_model", lambda _model: model)
    return seen


class Chat:
    def __init__(self, client: httpx2.AsyncClient, threads: AssistantThreads) -> None:
        self.client = client
        self.threads = threads

    async def send(
        self, text: str, message_id: str = "u1", model_id: str = "m1", **choice: Any
    ) -> list[dict]:
        message = {"id": message_id, "role": "user", "content": text}
        props = {"selection": {"model_id": model_id, **choice}}
        response = await self.client.post(
            f"{PREFIX}/agent/assistant/run",
            json=run_body([message], forwardedProps=props),
        )
        return sse_events(response.text)

    async def restored(self) -> list[tuple[str, str]]:
        response = await self.client.post(
            f"{PREFIX}/agent/assistant/connect", json=run_body([])
        )
        snapshots = [
            e for e in sse_events(response.text) if e["type"] == "MESSAGES_SNAPSHOT"
        ]
        messages = snapshots[0]["messages"] if snapshots else []
        return [
            (m["role"], m.get("content", ""))
            for m in messages
            if m["role"] != "activity"
        ]


@asynccontextmanager
async def open_chat(user: User = ALICE, **options: Any) -> AsyncIterator[Chat]:
    store = SqlConversationStore()
    files = make_files()
    threads = AssistantThreads(store, files)
    app = FastAPI()
    agents = AgentRegistry()
    agents.register(assistant_agent(threads, files, **options))
    app.include_router(
        create_copilotkit_router(
            agents,
            conversation_store=store,
            prefix=PREFIX,
            required_role=ASSISTANT_USER_ROLE.name,
        )
    )
    app.dependency_overrides[require_session] = lambda: user
    transport = httpx2.ASGITransport(app=app)
    async with httpx2.AsyncClient(transport=transport, base_url="http://t") as client:
        yield Chat(client, threads)


async def test_a_run_is_answered_stored_and_listed(
    scripted_model: list[AgentInfo],
) -> None:
    await add_model()
    async with open_chat() as chat:
        events = await chat.send("Wie ist  das Wetter?", web_search=True)

        assert events[-1]["type"] == "RUN_FINISHED"
        assert scripted_model[0].instructions == "Be kind."
        assert await chat.restored() == [
            ("user", "Wie ist  das Wetter?"),
            ("assistant", "answer 1"),
        ]
        [thread] = await chat.threads.list(ALICE.user_id)
        assert thread.title == "Wie ist das Wetter?"
        assert thread.selection == RunSelection(model_id="m1", web_search=True)
        assert await chat.threads.list(BOB.user_id) == []


@pytest.mark.usefixtures("scripted_model")
async def test_the_title_stays_and_the_selection_follows() -> None:
    await add_model()
    await add_model("m2")
    async with open_chat() as chat:
        await chat.send("eins")
        await chat.send("zwei", "u2", model_id="m2")
        [thread] = await chat.threads.list(ALICE.user_id)
        assert (thread.title, thread.selection.model_id) == ("eins", "m2")


@pytest.mark.parametrize(
    "row",
    [{"active": False}, {"requires_role": "vip"}, {"api_key": None}],
    ids=["inactive", "role", "no key"],
)
async def test_a_forged_model_is_refused(row: dict[str, Any]) -> None:
    await add_model(**row)
    async with open_chat() as chat:
        events = await chat.send("hi")
        assert events[-1]["code"] == "model_unavailable"
        assert await chat.restored() == []


async def test_a_run_without_selection_is_refused() -> None:
    async with open_chat() as chat:
        events = await chat.send("hi", model_id="")
        assert events[-1]["code"] == "invalid_selection"


@pytest.mark.usefixtures("scripted_model")
async def test_usage_is_reported_only_for_tracked_models() -> None:
    await add_model(on_azure=True)
    await add_model("free", enable_tracking=False)
    reports: list[RunUsageReport] = []

    async def report(usage: RunUsageReport) -> None:
        reports.append(usage)

    async with open_chat(usage_hook=report) as chat:
        await chat.send("eins")
        await chat.send("zwei", "u2", model_id="free")

    [usage] = reports
    assert (usage.model_id, usage.provider) == ("m1", "openai_azure")
    assert usage.usage.output_tokens > 0


@pytest.mark.usefixtures("scripted_model")
async def test_removed_messages_are_gone() -> None:
    await add_model()
    async with open_chat() as chat:
        await chat.send("eins", "u1")
        await chat.send("zwei", "u2")
        remove = chat.threads.remove_turn

        assert await remove(1, "thread-1", "u1", keep_question=True)
        assert [text for _, text in await chat.restored()] == [
            "eins",
            "zwei",
            "answer 3",
        ]
        assert await remove(1, "thread-1", "u1", keep_question=False)
        [thread] = await chat.threads.list(1)
        assert thread.title == "eins"
        record = await SqlConversationStore().read_record("thread-1")
        assert record is not None
        assert record.branches == []
        # Unknown turns change nothing, the last turn removes the thread.
        assert await remove(1, "thread-1", "nope", keep_question=False)
        assert not await remove(1, "thread-1", "u2", keep_question=False)
        assert await chat.threads.list(1) == []


@pytest.mark.usefixtures("scripted_model")
async def test_threads_of_others_are_out_of_reach() -> None:
    await add_model()
    async with open_chat() as chat:
        await chat.send("eins")
        assert not await chat.threads.remove_turn(
            BOB.user_id, "thread-1", "u1", keep_question=False
        )
        await chat.threads.delete(BOB.user_id, "thread-1")
        assert len(await chat.threads.list(ALICE.user_id)) == 1
        await chat.threads.delete(ALICE.user_id, "thread-1")
        assert await chat.threads.list(ALICE.user_id) == []


async def upload(user_id: int, name: str) -> StoredFile:
    return await make_files().upload(user_id, "thread-1", name, b"The code is 42")


async def test_files_follow_the_messages_that_refer_to_them(
    scripted_model: list[AgentInfo], monkeypatch: pytest.MonkeyPatch
) -> None:
    await add_model(supports_attachments=True)
    files = make_files()
    prompts: list[Any] = []

    async def answer(messages: list[ModelMessage], _: AgentInfo) -> AsyncIterator[str]:
        prompts.append(messages[-1].parts[-1].content)
        yield "ok"

    model = FunctionModel(stream_function=answer)
    monkeypatch.setattr(agent_module, "language_model", lambda _model: model)
    async with open_chat() as chat:
        file = await upload(1, "a.txt")
        source = {"type": "url", "mimeType": "text/plain"}
        url = f"http://t{FILES_PREFIX}/{file.file_id}"
        content = [
            {"type": "text", "text": "Code?"},
            {"type": "document", "source": {**source, "value": url}},
        ]
        await chat.send(content, "u1")
        await chat.send("und?", "u2")
        waiting = await upload(1, "waiting.txt")

        assert "The code is 42" in prompts[0][1]
        assert url in str(await chat.restored())
        assert await chat.threads.remove_turn(1, "thread-1", "u1", keep_question=False)
        assert [f.file_id for f in await files.newest_files(9)] == [waiting.file_id]
        await chat.threads.delete(1, "thread-1")
        assert await files.newest_files(9) == []
    assert scripted_model == []


async def test_a_run_tells_the_page_what_was_cut(
    scripted_model: list[AgentInfo],
) -> None:
    await add_model(supports_tools=False)
    async with open_chat() as chat:
        image = await make_files().upload(1, "thread-1", "a.png", PNG)
        await make_files().send(1, "thread-1", [image.file_id])
        events = await chat.send("hi")
    assert [e["value"] for e in events if e.get("name") == "appkit_notice"] == [
        "files_images_left_out"
    ]
    assert len(scripted_model) == 1


async def test_demo_threads_of_the_same_store_are_not_listed() -> None:
    store = SqlConversationStore()
    from pydantic_ai.conversation import Conversation  # noqa: PLC0415

    await store.save(
        Conversation(messages=[], conversation_id="demo"), scope=history_scope(1)
    )
    assert await AssistantThreads(store, make_files()).list(1) == []


def _input(**choice: Any) -> Any:
    from ag_ui.core import RunAgentInput  # noqa: PLC0415

    selection = {"model_id": "m1", **choice}
    return RunAgentInput.model_validate(
        run_body([], forwardedProps={"selection": selection})
    )


@pytest.mark.parametrize("supported", [True, False])
@pytest.mark.parametrize("role", [ASSISTANT_WEB_SEARCH_ROLE.name, "other"])
async def test_web_search_needs_model_and_role(supported: bool, role: str) -> None:
    await add_model(supports_search=supported)
    user = ALICE.model_copy(update={"roles": [role]})
    plan = await plan_run(user, _input(web_search=True))
    assert plan.features.web_search is (
        supported and role == ASSISTANT_WEB_SEARCH_ROLE.name
    )


async def test_only_offered_skills_reach_the_run() -> None:
    await add_model(processor_type="gemini", supports_skills=True)
    async with get_asyncdb_session() as session:
        common = {"provider": "gemini", "active": True, "bundle": b"zip"}
        session.add_all(
            [
                Skill(openai_id="a", name="a", **common),
                Skill(openai_id="b", name="b", required_role="vip", **common),
                Skill(openai_id="c", name="c", **{**common, "provider": "openai"}),
            ]
        )
    [model] = await available_models(ALICE)
    usable = usable_skills(await active_skills(), ALICE, model)
    assert [s.name for s in usable] == ["a"]

    plan = await plan_run(ALICE, _input(skill_ids=[1, 2, 3, 99]))
    assert [(s.name, s.bundle) for s in plan.features.skills] == [("a", b"zip")]


def test_default_model_skips_the_placeholder() -> None:
    lorem = ChatModel("l", "L", "l", "lorem_ipsum")
    real = ChatModel("r", "R", "r", "openai", api_key="secret")
    assert default_model([lorem, real]) is real
    assert default_model([lorem, real], "l") is lorem
    assert default_model([lorem], "gone") is lorem
    assert default_model([]) is None
    assert "secret" not in repr(real)


@pytest.mark.parametrize("props", [None, {}, {"selection": {"model_id": 3}}])
def test_a_malformed_selection_is_refused(props: Any) -> None:
    with pytest.raises(RunRejectedError):
        RunSelection.from_props(props)
