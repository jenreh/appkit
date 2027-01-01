"""The page states against a real database and conversation store."""

import inspect
from collections.abc import AsyncIterator, Iterator
from typing import Any, Self

import pytest
import reflex as rx
from _assistant_test_support import make_files, run_body
from ag_ui.core import RunAgentInput
from pydantic_ai.conversation import Conversation
from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart, UserPromptPart
from pydantic_ai.ui._utils import set_ui_message_id
from sqlalchemy import event
from sqlalchemy.engine import Engine

from appkit_assistant.backend.database.models import (
    AssistantAIModel,
    MCPServer,
    Skill,
    UserPrompt,
)
from appkit_assistant.backend.services.skill_service import compute_api_key_hash
from appkit_assistant.bridge import thread_opened
from appkit_assistant.chat.selection import RunSelection
from appkit_assistant.chat.threads import AssistantThreads
from appkit_assistant.configuration import files_config
from appkit_assistant.models import ChatCommand
from appkit_assistant.roles import ASSISTANT_WEB_SEARCH_ROLE
from appkit_assistant.state import (
    ChatSelectionState,
    ChatState,
    McpSignInState,
    PromptPaletteState,
)
from appkit_assistant.state import chat as chat_module
from appkit_assistant.state import selection as selection_module
from appkit_assistant.state import sign_in as sign_in_module
from appkit_assistant.state.chat import ThreadItem
from appkit_assistant.state.selection import ModelOption
from appkit_auth.database import UserEntity
from appkit_auth.users import User
from appkit_commons.database.session import get_asyncdb_session
from appkit_copilotkit.backend.runtime import (
    RunningThread,
    ThreadActivity,
    history_scope,
)
from appkit_copilotkit.backend.runtime.sql_store import SqlConversationStore

pytestmark = pytest.mark.usefixtures("database")

STORE = SqlConversationStore()
ALICE = User(id=1, user_id=1, name="Alice", is_verified=True, roles=["expert"])


FOLLOW_UPS = {"refresh_threads", "delete_message"}
OPENING_NAME = "appkit_assistant_opening"


def _name(event: Any) -> str:
    handler = getattr(event, "handler", event)
    return getattr(handler.fn, "__name__", "")


class Session:
    """Stands in for ``UserSession``."""

    def __init__(self, user: User | None) -> None:
        self.user = user

    @property
    async def authenticated_user(self) -> User | None:
        return self.user


class Page:
    """The three states of one browser tab."""

    def __init__(self, user: User | None) -> None:
        self.session = Session(user)
        self.selection = ChatSelectionState(_reflex_internal_init=True)
        self.chat = ChatState(_reflex_internal_init=True)
        self.prompts = PromptPaletteState(_reflex_internal_init=True)

    async def get_state(self, state: type) -> Any:
        return self.selection if state is ChatSelectionState else self.session

    async def fire(self, state: rx.State, handler: str, *args: Any) -> list[Any]:
        """Run an event handler and return the events it sends.

        The events that a page never waits for run at once: they fill the list,
        delete, and tell the browser that a thread is open.
        """
        sent = await self.send(state, handler, *args)
        left = []
        for spec in sent:
            name = _name(spec)
            if name in FOLLOW_UPS:
                values = [v._var_value for _, v in getattr(spec, "args", ())]
                left += await self.fire(state, name, *values)
            elif name != "watch_runs" and OPENING_NAME not in str(spec):
                left.append(spec)
        return left

    async def send(self, state: rx.State, handler: str, *args: Any) -> list[Any]:
        """Run only this event handler and return all events it sends."""
        result = type(state).event_handlers[handler].fn(state, *args)
        if hasattr(result, "__aiter__"):
            found = [event async for event in result if event is not None]
        else:
            found = [await result if inspect.iscoroutine(result) else result]
        flat = [
            e for item in found for e in (item if isinstance(item, list) else [item])
        ]
        return [event for event in flat if event is not None]


def lock_nothing(monkeypatch: pytest.MonkeyPatch, state: type[rx.State]) -> None:
    """Let a background event change the state without Reflex's lock."""

    async def enter(self: rx.State) -> rx.State:
        return self

    async def leave(_self: rx.State, *_exc: object) -> None:
        return None

    monkeypatch.setattr(state, "__aenter__", enter)
    monkeypatch.setattr(state, "__aexit__", leave)


@pytest.fixture
def page(monkeypatch: pytest.MonkeyPatch) -> Page:
    page = Page(ALICE)
    for state in (ChatSelectionState, ChatState, PromptPaletteState):

        async def get_state(_self: Self, wanted: type) -> Any:
            return await page.get_state(wanted)

        monkeypatch.setattr(state, "get_state", get_state)
        lock_nothing(monkeypatch, state)
    return page


@pytest.fixture
def queries() -> Iterator[list[str]]:
    """The SQL sent so far. A round trip can cost more than the query itself."""
    sent: list[str] = []

    def record(_conn: Any, _cursor: Any, statement: str, *_: Any) -> None:
        sent.append(statement)

    event.listen(Engine, "before_cursor_execute", record)
    yield sent
    event.remove(Engine, "before_cursor_execute", record)


@pytest.fixture
async def rows(database: None) -> None:  # noqa: ARG001
    model = {"processor_type": "openai", "active": True, "api_key": "k"}
    full = {"supports_tools": True, "supports_search": True, "supports_skills": True}
    async with get_asyncdb_session() as session:
        session.add_all(
            [
                AssistantAIModel(model_id="full", text="A", model="m", **model, **full),
                AssistantAIModel(model_id="plain", text="B", model="m", **model),
                MCPServer(id=1, name="Open", url="http://a", headers="{}", active=True),
                MCPServer(
                    id=2,
                    name="Closed",
                    url="http://b",
                    headers="{}",
                    active=True,
                    required_role="boss",
                ),
            ]
        )


class TestSelection:
    @pytest.mark.usefixtures("rows")
    async def test_load_offers_what_the_user_may_use(self, page: Page) -> None:
        await page.fire(page.selection, "load")
        assert [m.model_id for m in page.selection.models] == ["full", "plain"]
        assert page.selection.model_id == "full"
        assert [s.name for s in page.selection.servers] == ["Open"]
        assert page.selection.max_file_bytes == files_config().max_file_bytes

    @pytest.mark.usefixtures("rows")
    async def test_another_model_needs_no_query(
        self, page: Page, queries: list[str]
    ) -> None:
        account = {"provider": "openai", "api_key_hash": compute_api_key_hash("k")}
        async with get_asyncdb_session() as session:
            session.add(Skill(openai_id="s", name="s", active=True, **account))
        await page.fire(page.selection, "load")
        queries.clear()
        await page.fire(page.selection, "select_model", "plain")
        assert page.selection.skills == []
        await page.fire(page.selection, "select_model", "full")
        assert [s.name for s in page.selection.skills] == ["s"]
        assert queries == []

    def test_page_state_holds_no_model_secrets(self) -> None:
        assert not {"api_key", "base_url"} & set(ModelOption.model_fields)

    @pytest.mark.usefixtures("rows")
    async def test_a_model_without_tools_drops_the_tools(self, page: Page) -> None:
        page.session.user = ALICE.model_copy(
            update={"roles": [ASSISTANT_WEB_SEARCH_ROLE.name]}
        )
        await page.fire(page.selection, "load")
        await page.fire(page.selection, "toggle_server", 1, True)
        await page.fire(page.selection, "toggle_web_search")
        choice = RunSelection.from_props(page.selection.run_properties)
        assert (choice.mcp_server_ids, choice.web_search) == ((1,), True)

        await page.fire(page.selection, "select_model", "plain")
        choice = RunSelection.from_props(page.selection.run_properties)
        assert choice == RunSelection(model_id="plain")

    async def test_nothing_is_offered_without_a_user(self, page: Page) -> None:
        page.selection.model_id = "full"
        page.session.user = None
        await page.fire(page.selection, "load")
        assert (page.selection.model_id, page.selection.models) == ("", [])

    @pytest.mark.usefixtures("rows")
    async def test_restore_ignores_a_model_that_is_gone(self, page: Page) -> None:
        await page.fire(page.selection, "load")
        await page.selection.restore(
            RunSelection(model_id="gone", mcp_server_ids=(1,), skill_ids=(99,))
        )
        assert page.selection.model_id == "full"
        assert (page.selection.server_ids, page.selection.skill_ids) == ([1], [])


@pytest.fixture
def threads(monkeypatch: pytest.MonkeyPatch) -> AssistantThreads:
    threads = AssistantThreads(STORE, make_files())
    monkeypatch.setattr(chat_module, "assistant_threads", lambda: threads)
    return threads


@pytest.fixture(autouse=True)
def activity(monkeypatch: pytest.MonkeyPatch) -> ThreadActivity:
    activity = ThreadActivity()
    monkeypatch.setattr(chat_module, "thread_activity", lambda: activity)
    return activity


def start_run(
    activity: ThreadActivity, thread_id: str, text: str = "Eine Frage"
) -> RunningThread:
    message = {"id": "u1", "role": "user", "content": text}
    selection = {"model_id": "full", "mcp_server_ids": [1]}
    body = run_body([message], forwardedProps={"selection": selection})
    run_input = RunAgentInput.model_validate(body | {"threadId": thread_id})
    return activity.start(ALICE.user_id, run_input)


def listed(page: Page) -> list[tuple[str, str]]:
    return [(t.thread_id, t.status) for t in page.chat.threads]


async def add_thread(threads: AssistantThreads, thread_id: str, user_id: int) -> None:
    question = ModelRequest(parts=[UserPromptPart("question")])
    set_ui_message_id(question, "u1")
    messages = [question, ModelResponse(parts=[TextPart("answer")])]
    await STORE.save(
        Conversation(messages=messages, conversation_id=thread_id),
        scope=history_scope(user_id),
    )
    await threads.record_run(user_id, thread_id, RunSelection(model_id="full"))


class TestThreads:
    async def test_load_opens_a_new_thread_and_lists_only_own(
        self, page: Page, threads: AssistantThreads
    ) -> None:
        await add_thread(threads, "mine", 1)
        await add_thread(threads, "foreign", 2)
        await page.fire(page.chat, "load")
        assert [t.thread_id for t in page.chat.threads] == ["mine"]
        assert page.chat.thread_id not in {"", "mine"}

    async def test_a_foreign_thread_cannot_be_opened(
        self, page: Page, threads: AssistantThreads
    ) -> None:
        await add_thread(threads, "foreign", 2)
        await page.fire(page.chat, "load")
        opened = page.chat.thread_id
        assert await page.fire(page.chat, "open_thread", "foreign")
        assert page.chat.thread_id == opened

    async def test_another_user_starts_afresh(
        self, page: Page, threads: AssistantThreads
    ) -> None:
        await add_thread(threads, "mine", 1)
        await page.fire(page.chat, "load")
        await page.fire(page.chat, "open_thread", "mine")
        page.session.user = User(id=2, user_id=2, name="Bob", is_verified=True)
        await page.fire(page.chat, "load")
        assert page.chat.thread_id != "mine"
        assert page.chat.threads == []

    @pytest.mark.usefixtures("rows")
    async def test_opening_restores_the_choices(
        self, page: Page, threads: AssistantThreads
    ) -> None:
        await add_thread(threads, "mine", 1)
        await page.fire(page.selection, "load")
        await page.fire(page.selection, "select_model", "plain")
        await page.fire(page.chat, "open_thread", "mine")
        assert (page.chat.thread_id, page.selection.model_id) == ("mine", "full")

    @pytest.mark.usefixtures("rows")
    async def test_opening_a_listed_thread_needs_no_query(
        self, page: Page, threads: AssistantThreads, queries: list[str]
    ) -> None:
        await add_thread(threads, "mine", 1)
        await page.fire(page.selection, "load")
        await page.fire(page.selection, "select_model", "plain")
        await page.fire(page.chat, "load")
        queries.clear()
        await page.fire(page.chat, "open_thread", "mine")
        assert (page.chat.thread_id, page.selection.model_id) == ("mine", "full")
        assert queries == []

    async def test_a_listed_thread_of_another_user_is_not_opened(
        self, page: Page, threads: AssistantThreads
    ) -> None:
        await add_thread(threads, "mine", 1)
        await page.fire(page.chat, "load")
        page.session.user = User(id=2, user_id=2, name="Bob", is_verified=True)
        assert await page.fire(page.chat, "open_thread", "mine")
        assert page.chat.thread_id != "mine"

    async def test_only_an_unlisted_thread_is_new(
        self, page: Page, threads: AssistantThreads
    ) -> None:
        await add_thread(threads, "mine", 1)
        await page.fire(page.chat, "load")
        assert page.chat.is_new
        await page.fire(page.chat, "open_thread", "mine")
        assert not page.chat.is_new
        await page.fire(page.chat, "new_thread")
        assert page.chat.is_new

    async def test_clearing_deletes_the_stored_thread(
        self, page: Page, threads: AssistantThreads
    ) -> None:
        await add_thread(threads, "mine", 1)
        await page.fire(page.chat, "load")
        await page.fire(page.chat, "open_thread", "mine")
        assert await page.fire(page.chat, "clear_thread")
        await page.fire(page.chat, "delete_thread", "mine")
        assert page.chat.thread_id != "mine"
        assert await threads.list(1) == []

    async def test_deleting_the_only_question_ends_the_thread(
        self, page: Page, threads: AssistantThreads
    ) -> None:
        await add_thread(threads, "mine", 1)
        await page.fire(page.chat, "load")
        await page.fire(page.chat, "open_thread", "mine")
        message = {"id": "u1", "turn_id": "u1", "role": "user", "text": "question"}
        await page.fire(page.chat, "act_on_message", "delete", message)
        assert page.chat.thread_id != "mine"

    async def test_a_failed_run_is_explained(
        self, page: Page, threads: AssistantThreads
    ) -> None:
        run = {"thread_id": "t", "code": "", "message": ""}
        assert await page.fire(page.chat, "finish_run", run) == []
        run["code"] = "model_overloaded"
        (toast,) = await page.fire(page.chat, "finish_run", run)
        assert "überlastet" in str(toast.args)


class TestParallelThreads:
    """Several threads answer at once, also those that are not open."""

    async def test_a_running_thread_is_listed_before_it_is_stored(
        self, page: Page, threads: AssistantThreads, activity: ThreadActivity
    ) -> None:
        await add_thread(threads, "old", 1)
        start_run(activity, "new", "Wie  wird das\nWetter?")
        await page.fire(page.chat, "load")
        assert listed(page) == [("new", "running"), ("old", "")]
        assert page.chat.threads[0].title == "Wie wird das Wetter?"

    @pytest.mark.usefixtures("rows")
    async def test_an_unsaved_thread_can_be_opened_again(
        self, page: Page, threads: AssistantThreads, activity: ThreadActivity
    ) -> None:
        start_run(activity, "new")
        await page.fire(page.selection, "load")
        assert await page.fire(page.chat, "open_thread", "new") == []
        assert page.chat.thread_id == "new"
        assert page.selection.server_ids == [1]

    async def test_a_finished_thread_is_marked_until_it_is_opened(
        self, page: Page, threads: AssistantThreads, activity: ThreadActivity
    ) -> None:
        await add_thread(threads, "mine", 1)
        activity.finish(1, start_run(activity, "mine"), failed=False)
        await page.fire(page.chat, "load")
        assert listed(page) == [("mine", "done")]
        await page.fire(page.chat, "open_thread", "mine")
        assert listed(page) == [("mine", "")]

    async def test_the_open_thread_is_never_unread(
        self, page: Page, threads: AssistantThreads, activity: ThreadActivity
    ) -> None:
        await add_thread(threads, "mine", 1)
        await page.fire(page.chat, "load")
        await page.fire(page.chat, "open_thread", "mine")
        activity.finish(1, start_run(activity, "mine"), failed=True)
        await page.fire(page.chat, "load")
        assert listed(page) == [("mine", "")]

    async def test_a_running_thread_is_not_deleted(
        self, page: Page, threads: AssistantThreads, activity: ThreadActivity
    ) -> None:
        await add_thread(threads, "mine", 1)
        start_run(activity, "mine")
        events = await page.fire(page.chat, "delete_thread", "mine")
        assert "antwortet noch" in str(events[0].args)
        assert len(await threads.list(1)) == 1

    async def test_a_message_is_not_deleted_while_its_answer_is_saved(
        self, page: Page, threads: AssistantThreads, activity: ThreadActivity
    ) -> None:
        await add_thread(threads, "mine", 1)
        await page.fire(page.chat, "load")
        await page.fire(page.chat, "open_thread", "mine")
        start_run(activity, "mine")
        message = {"id": "u1", "turn_id": "u1", "role": "user", "text": "question"}
        events = await page.fire(page.chat, "act_on_message", "delete", message)
        assert "gerade geändert" in str(events[0].args)
        assert len(await threads.list(1)) == 1

    async def test_watching_follows_runs_until_all_are_done(
        self,
        page: Page,
        threads: AssistantThreads,
        activity: ThreadActivity,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        await add_thread(threads, "a", 1)
        await page.fire(page.chat, "load")
        run = start_run(activity, "a")
        seen: list[list[tuple[str, str]]] = []

        async def tick(_seconds: float) -> None:
            seen.append(listed(page))
            if len(seen) == 2:
                activity.finish(1, run, failed=False)

        monkeypatch.setattr(chat_module, "sleep", tick)
        await page.fire(page.chat, "watch_runs")
        assert seen[0] == [("a", "running")]
        assert seen[-1] == [("a", "done")]

    async def test_watching_idle_threads_needs_no_query(
        self,
        page: Page,
        threads: AssistantThreads,
        monkeypatch: pytest.MonkeyPatch,
        queries: list[str],
    ) -> None:
        async def tick(_seconds: float) -> None:
            return None

        monkeypatch.setattr(chat_module, "sleep", tick)
        await add_thread(threads, "a", 1)
        await page.fire(page.chat, "load")
        queries.clear()
        await page.fire(page.chat, "watch_runs")
        assert queries == []


def test_the_browser_preloads_only_the_newest_threads(page: Page) -> None:
    page.chat.threads = [ThreadItem(thread_id=str(n), title="") for n in range(8)]
    assert page.chat.recent_thread_ids == ["0", "1", "2", "3", "4"]


class TestSearch:
    def found(self, page: Page, text: str) -> list[str]:
        page.chat.query = text
        return [t.thread_id for t in page.chat.found_threads]

    def test_every_word_must_be_in_the_title(self, page: Page) -> None:
        page.chat.threads = [
            ThreadItem(thread_id="1", title="Wetter in Gütersloh"),
            ThreadItem(thread_id="2", title="Wetter in Berlin"),
        ]
        assert self.found(page, "") == ["1", "2"]
        assert self.found(page, " gütersloh  WETTER") == ["1"]
        assert self.found(page, "Paris") == []

    async def test_a_reload_shows_all_threads_again(
        self, page: Page, threads: AssistantThreads
    ) -> None:
        await page.fire(page.chat, "search", "wetter")
        assert page.chat.query == "wetter"
        await page.fire(page.chat, "load")
        assert page.chat.query == ""


@pytest.fixture
def sign_in(page: Page, monkeypatch: pytest.MonkeyPatch) -> McpSignInState:
    async def get_state(_self: Self, wanted: type) -> Any:
        return await page.get_state(wanted)

    async def url(_server: MCPServer, _user_id: int) -> str:
        return "https://login.test/?a='b'"

    monkeypatch.setattr(McpSignInState, "get_state", get_state)
    lock_nothing(monkeypatch, McpSignInState)
    monkeypatch.setattr(sign_in_module, "sign_in_url", url)
    return McpSignInState(_reflex_internal_init=True)


@pytest.mark.usefixtures("rows")
class TestSignIn:
    async def test_a_refused_run_asks_for_the_sign_in(
        self, page: Page, threads: AssistantThreads
    ) -> None:
        run = {"thread_id": "t", "code": "mcp_auth_required", "message": "1"}
        (event,) = await page.fire(page.chat, "finish_run", run)
        assert "ask" in str(event.handler.fn)

    async def test_the_question_is_sent_again_after_the_sign_in(
        self, page: Page, sign_in: McpSignInState
    ) -> None:
        # A waiting note and its end.
        assert len(await page.fire(sign_in, "ask", "1")) == 2
        assert (sign_in.server_name, bool(sign_in.url)) == ("Open", True)
        assert await page.fire(sign_in, "start")
        assert await page.fire(sign_in, "resume")
        assert sign_in.url == ""
        # A sign-in that nothing waits for, such as in another window.
        assert await page.fire(sign_in, "resume") == []

    @pytest.mark.parametrize("server_id", ["2", "99", "x"])
    async def test_servers_the_user_may_not_use_are_ignored(
        self, page: Page, sign_in: McpSignInState, server_id: str
    ) -> None:
        await page.fire(sign_in, "ask", server_id)
        assert sign_in.url == ""


class TestPrompts:
    async def add_prompt(self, user_id: int, handle: str, **values: Any) -> None:
        async with get_asyncdb_session() as session:
            session.add(
                UserPrompt(
                    user_id=user_id,
                    handle=handle,
                    prompt_text=f"text of {handle}",
                    version=1,
                    is_latest=True,
                    **values,
                )
            )

    async def test_own_prompts_can_be_edited_shared_ones_not(self, page: Page) -> None:
        async with get_asyncdb_session() as session:
            session.add(UserEntity(id=2, name="Bob", email="bob@agent.test"))
        await self.add_prompt(1, "own")
        await self.add_prompt(2, "private")
        await self.add_prompt(2, "shared", is_shared=True)
        await page.fire(page.prompts, "load")
        found = [(c.label, c.editable, bool(c.group)) for c in page.prompts.commands]
        assert found == [("own", True, False), ("shared", False, True)]

    @pytest.mark.usefixtures("rows")
    async def test_a_prompt_brings_its_text_and_tools(self, page: Page) -> None:
        async with get_asyncdb_session() as session:
            skill = Skill(
                openai_id="s1", name="Charts", active=True, api_key_hash="other"
            )
            session.add(skill)
            await session.flush()
            skill_id = skill.id
        await self.add_prompt(1, "own", mcp_server_ids=[1, 2], skill_ids=[skill_id])
        await page.fire(page.selection, "load")
        (event,) = await page.fire(page.prompts, "use", "own")
        assert "text of own" in str(event.args)
        assert page.selection.server_ids == [1]

    async def test_a_private_prompt_of_others_stays_private(self, page: Page) -> None:
        await self.add_prompt(2, "private")
        assert await page.fire(page.prompts, "use", "private") == []


async def test_a_logout_forgets_what_the_user_saw(page: Page) -> None:
    page.chat.threads = [ThreadItem(thread_id="t", title="Privat")]
    page.chat.thread_id = "t"
    page.selection.model_id = "gpt"
    page.prompts.commands = [ChatCommand(id="p", label="p")]
    for state in (page.chat, page.selection, page.prompts):
        await page.fire(state, "forget")
    assert (page.chat.threads, page.chat.thread_id) == ([], "")
    assert page.selection.model_id == ""
    assert page.prompts.commands == []


@pytest.mark.parametrize(
    ("state", "handler"),
    [
        (ChatState, "refresh_threads"),
        (ChatState, "delete_thread"),
        (ChatState, "delete_message"),
        (ChatSelectionState, "load"),
        (PromptPaletteState, "load"),
        (PromptPaletteState, "use"),
        (McpSignInState, "ask"),
    ],
)
def test_slow_events_run_in_the_background(state: type[rx.State], handler: str) -> None:
    assert state.event_handlers[handler].is_background


class TestWithoutWaiting:
    async def test_a_page_opens_without_a_query(
        self,
        page: Page,
        threads: AssistantThreads,
        queries: list[str],
    ) -> None:
        await page.send(page.chat, "load")
        assert page.chat.thread_id
        assert page.chat.loading
        assert queries == []

    async def test_the_end_of_a_run_blocks_nothing(
        self,
        page: Page,
        threads: AssistantThreads,
        queries: list[str],
    ) -> None:
        run = {"thread_id": "t", "code": "", "message": ""}
        assert len(await page.send(page.chat, "finish_run", run)) == 1
        assert queries == []

    async def test_a_new_chat_has_the_id_the_browser_already_shows(
        self,
        page: Page,
        threads: AssistantThreads,
    ) -> None:
        await page.fire(page.chat, "load")
        announced = page.chat.next_thread_id
        await page.fire(page.chat, "new_thread")
        assert page.chat.thread_id == announced
        assert page.chat.next_thread_id not in {"", announced}

    @pytest.mark.parametrize("thread_id", ["mine", "unknown"])
    async def test_the_browser_hears_that_opening_ended(
        self,
        page: Page,
        threads: AssistantThreads,
        thread_id: str,
    ) -> None:
        await add_thread(threads, "mine", 1)
        await page.fire(page.chat, "load")
        events = await page.send(page.chat, "open_thread", thread_id)
        assert str(thread_opened(thread_id).args) in [str(e.args) for e in events]


class SlowThreads:
    """Lets something happen while the list is being read."""

    def __init__(self, threads: AssistantThreads, meanwhile: Any) -> None:
        self._threads, self._meanwhile = threads, meanwhile

    async def list(self, user_id: int) -> Any:
        found = await self._threads.list(user_id)
        meanwhile, self._meanwhile = self._meanwhile, None
        if meanwhile is not None:
            await meanwhile()
        return found

    def __getattr__(self, name: str) -> Any:
        return getattr(self._threads, name)


class TestLateAnswers:
    """What was read before a change must not undo it."""

    async def test_a_deleted_thread_does_not_come_back(
        self,
        page: Page,
        threads: AssistantThreads,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        await add_thread(threads, "a", 1)
        await add_thread(threads, "b", 1)

        async def delete() -> None:
            await page.fire(page.chat, "delete_thread", "a")

        slow = SlowThreads(threads, delete)
        monkeypatch.setattr(chat_module, "assistant_threads", lambda: slow)
        await page.fire(page.chat, "refresh_threads")
        assert listed(page) == [("b", "")]
        assert page.chat.deleting_id == ""

    async def test_the_threads_of_a_user_who_left_are_not_shown(
        self,
        page: Page,
        threads: AssistantThreads,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        await add_thread(threads, "mine", 1)

        async def leave() -> None:
            page.session.user = User(id=2, user_id=2, name="Bob", is_verified=True)

        slow = SlowThreads(threads, leave)
        monkeypatch.setattr(chat_module, "assistant_threads", lambda: slow)
        await page.fire(page.chat, "refresh_threads")
        assert page.chat.threads == []

    async def test_a_failed_read_ends_the_loading(
        self,
        page: Page,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        class Broken:
            async def list(self, _user_id: int) -> None:
                raise ConnectionError

        monkeypatch.setattr(chat_module, "assistant_threads", Broken)
        page.chat.loading = True
        with pytest.raises(ConnectionError):
            await page.fire(page.chat, "refresh_threads")
        assert not page.chat.loading

    async def test_deleting_leaves_a_thread_opened_meanwhile(
        self,
        page: Page,
        threads: AssistantThreads,
    ) -> None:
        await add_thread(threads, "a", 1)
        await add_thread(threads, "b", 1)
        await page.fire(page.chat, "load")
        await page.fire(page.chat, "open_thread", "a")
        deleting: AsyncIterator[Any] = ChatState.event_handlers["delete_thread"].fn(
            page.chat, "a"
        )
        page.chat.thread_id = "b"
        assert [event async for event in deleting]
        assert page.chat.thread_id == "b"

    @pytest.mark.usefixtures("rows")
    async def test_choices_of_a_thread_wait_for_the_models(
        self,
        page: Page,
        monkeypatch: pytest.MonkeyPatch,
    ) -> None:
        """The user opens a thread while the models are still being read."""
        read = selection_module.available_models

        async def slowly(user: User) -> Any:
            await page.selection.restore(RunSelection(model_id="plain"))
            return await read(user)

        monkeypatch.setattr(selection_module, "available_models", slowly)
        await page.fire(page.selection, "load")
        assert page.selection.model_id == "plain"
        assert not page.selection.loading


@pytest.mark.usefixtures("rows")
async def test_a_message_waits_for_the_first_model(page: Page) -> None:
    assert not page.selection.can_send
    await page.fire(page.selection, "load")
    assert page.selection.can_send
    page.selection.loading = True
    assert page.selection.can_send


async def test_deleting_a_message_says_so(
    page: Page,
    threads: AssistantThreads,
    activity: ThreadActivity,
) -> None:
    await add_thread(threads, "mine", ALICE.user_id)
    await page.fire(page.chat, "load")
    await page.fire(page.chat, "open_thread", "mine")
    message = {"id": "u1", "turn_id": "u1", "role": "assistant", "text": "answer"}
    first, *rest = await page.fire(page.chat, "act_on_message", "delete", message)
    assert "wird gelöscht" in str(first.args)
    assert "dismiss" in str(rest[-1])
    assert start_run(activity, "mine")
