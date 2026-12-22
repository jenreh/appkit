"""The thread list, the open thread and what happens to its messages."""

import logging
from asyncio import sleep
from typing import Any, Final
from uuid import uuid4

import reflex as rx
from pydantic import BaseModel
from reflex.event import EventSpec

from appkit_copilotkit.backend.runtime import ThreadStatus
from appkit_copilotkit_assistant.bridge import remove_chat_turn
from appkit_copilotkit_assistant.chat.mcp import MCP_AUTH_REQUIRED
from appkit_copilotkit_assistant.chat.selection import RunSelection
from appkit_copilotkit_assistant.chat.threads import (
    ConversationConflict,
    starting_thread,
)
from appkit_copilotkit_assistant.setup import assistant_threads, thread_activity
from appkit_copilotkit_assistant.state.selection import ChatSelectionState
from appkit_copilotkit_assistant.state.sign_in import McpSignInState
from appkit_copilotkit_assistant.texts import (
    UNTITLED,
    notice_text,
    run_error_text,
    upload_error_text,
)
from appkit_user.authentication.states import UserSession

logger = logging.getLogger(__name__)

DOWNLOAD: Final = "download"
DELETE: Final = "delete"
WATCH_INTERVAL_S: Final = 0.5
# The browser reports a run before its request reaches the server.
WATCH_IDLE_TICKS: Final = 10


class ThreadItem(BaseModel):
    thread_id: str
    title: str
    status: str = ""
    """A ``ThreadStatus``, or empty for a thread with nothing new."""


BEING_CHANGED: Final = "Der Chat wird gerade geändert. Bitte erneut versuchen."


def _error(text: str) -> EventSpec:
    return rx.toast.error(text, position="top-right", close_button=True)


class ChatState(rx.State):
    """Which thread is open. The browser loads its messages from the runtime."""

    threads: list[ThreadItem] = []
    thread_id: str = ""
    loading: bool = True
    deleting_id: str = ""
    query: str = ""
    _user_id: int = 0
    _watcher: int = 0
    _selections: dict[str, RunSelection | None] = {}
    """What the last run of each listed thread used."""

    @rx.var
    def is_new(self) -> bool:
        """Whether the open thread has no messages that the chat must wait for."""
        return not self._lists(self.thread_id)

    @rx.var
    def found_threads(self) -> list[ThreadItem]:
        """The threads whose title contains every word of the query."""
        words = self.query.casefold().split()
        return [
            thread
            for thread in self.threads
            if all(word in thread.title.casefold() for word in words)
        ]

    @rx.event
    async def load(self) -> Any:
        """Open the page: a new thread, or the one that was open before."""
        user_id = await self._current_user_id()
        if user_id != self._user_id:
            self.reset()
            self._user_id = user_id
        if not self.thread_id:
            self.thread_id = str(uuid4())
        self.query = ""
        await self._refresh()
        self.loading = False
        return ChatState.watch_runs

    @rx.event
    def forget(self) -> None:
        """The user logs out."""
        self.reset()

    @rx.event
    def search(self, text: str) -> None:
        self.query = text

    @rx.event
    async def new_thread(self) -> None:
        self.thread_id = str(uuid4())

    @rx.event
    async def open_thread(self, thread_id: str) -> EventSpec | None:
        user_id = await self._current_user_id()
        thread_activity().mark_seen(user_id, thread_id)
        # The user waits for the thread, so a listed one is opened without a query.
        if user_id != self._user_id or not self._lists(thread_id):
            await self._refresh()
        if not self._lists(thread_id):
            return _error("Chat nicht gefunden.")
        self.thread_id = thread_id
        self.threads = [
            t.model_copy(update={"status": ""})
            if t.thread_id == thread_id and t.status != ThreadStatus.RUNNING
            else t
            for t in self.threads
        ]
        selection = await self.get_state(ChatSelectionState)
        await selection.restore(self._selections.get(thread_id))
        return None

    @rx.event
    async def delete_thread(self, thread_id: str) -> Any:
        user_id = await self._current_user_id()
        if thread_activity().find(user_id, thread_id) is not None:
            yield _error("Der Chat antwortet noch oder wird gespeichert.")
            return
        self.deleting_id = thread_id
        yield
        try:
            await assistant_threads().delete(user_id, thread_id)
        except ConversationConflict:
            yield _error(BEING_CHANGED)
        else:
            thread_activity().mark_seen(user_id, thread_id)
            if thread_id == self.thread_id:
                self.thread_id = str(uuid4())
            yield rx.toast.info(
                "Chat gelöscht.", position="top-right", close_button=True
            )
        self.deleting_id = ""
        await self._refresh()

    @rx.event
    async def clear_thread(self) -> Any:
        """Remove all messages of the open thread and its tools."""
        selection = await self.get_state(ChatSelectionState)
        selection.clear_tools()
        if self._lists(self.thread_id):
            return ChatState.delete_thread(self.thread_id)
        self.thread_id = str(uuid4())
        return None

    @rx.event(background=True)
    async def watch_runs(self) -> None:
        """Keep the list current while threads answer, also those not open.

        The newest watcher takes over from the ones before it.
        """
        async with self:
            self._watcher += 1
            watcher, user_id = self._watcher, await self._current_user_id()
            shown = {t.thread_id: t.status for t in self.threads if t.status}
        activity = thread_activity()
        idle_ticks = 0
        while user_id and idle_ticks < WATCH_IDLE_TICKS:
            statuses = activity.statuses(user_id)
            if statuses != shown:
                async with self:
                    if (self._watcher, self._user_id) != (watcher, user_id):
                        return
                    await self._refresh()
                shown = dict(statuses)
            running = ThreadStatus.RUNNING in statuses.values()
            idle_ticks = 0 if running else idle_ticks + 1
            await sleep(WATCH_INTERVAL_S)

    @rx.event
    async def finish_run(self, run: dict[str, str]) -> Any:
        """The browser saw the end of a run."""
        await self._refresh()
        code = run.get("code")
        if code == MCP_AUTH_REQUIRED:
            return McpSignInState.ask(run["message"])
        if code:
            return _error(run_error_text(code))
        return None

    @rx.event
    def show_notice(self, code: str) -> EventSpec | None:
        """Something the user should know about the running answer."""
        text = notice_text(code)
        return rx.toast.warning(text, position="top-right") if text else None

    @rx.event
    def report_failed_upload(self, failure: dict[str, str]) -> EventSpec:
        return _error(
            upload_error_text(failure.get("code", ""), failure.get("name", ""))
        )

    @rx.event
    async def act_on_message(self, action: str, message: dict[str, str]) -> Any:
        if action == DOWNLOAD:
            return rx.download(data=message["text"], filename="nachricht.md")
        if action == DELETE:
            return await self._delete_message(message)
        logger.warning("Unknown message action: %s", action)
        return None

    async def _delete_message(self, message: dict[str, str]) -> EventSpec:
        """A question goes with its answer, an answer goes alone."""
        user_id = await self._current_user_id()
        if thread_activity().find(user_id, self.thread_id) is not None:
            # A stopped answer that is still being saved would bring it back.
            return _error(BEING_CHANGED)
        whole_turn = message["role"] == "user"
        try:
            remains = await assistant_threads().remove_turn(
                user_id,
                self.thread_id,
                message["turn_id"],
                keep_question=not whole_turn,
            )
        except ConversationConflict:
            return _error(BEING_CHANGED)
        if not remains:
            self.thread_id = str(uuid4())
            await self._refresh()
        return remove_chat_turn(message["turn_id"], whole_turn=whole_turn)

    def _lists(self, thread_id: str) -> bool:
        return any(thread.thread_id == thread_id for thread in self.threads)

    async def _refresh(self) -> None:
        user_id = await self._current_user_id()
        if not user_id:
            self.threads = []
            self._selections = {}
            return
        activity = thread_activity()
        # Asked first: a run that ends meanwhile is stored and listed below.
        running = activity.running(user_id)
        stored = await assistant_threads().list(user_id)
        known = {thread.thread_id for thread in stored}
        new = [starting_thread(run) for run in running if run.thread_id not in known]
        threads = [*new, *stored]
        activity.mark_seen(user_id, self.thread_id)
        statuses = activity.statuses(user_id)
        self.threads = [
            ThreadItem(
                thread_id=thread.thread_id,
                title=thread.title or UNTITLED,
                status=statuses.get(thread.thread_id, ""),
            )
            for thread in threads
        ]
        self._selections = {thread.thread_id: thread.selection for thread in threads}

    async def _current_user_id(self) -> int:
        session = await self.get_state(UserSession)
        user = await session.authenticated_user
        return user.user_id if user else 0


__all__ = ["DELETE", "DOWNLOAD", "ChatState", "ThreadItem"]
