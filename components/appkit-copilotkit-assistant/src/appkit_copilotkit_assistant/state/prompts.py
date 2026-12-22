"""Saved prompts, offered as ``/`` commands in the composer."""

import logging
from collections.abc import AsyncIterator
from dataclasses import dataclass

import reflex as rx
from reflex.event import EventSpec

from appkit_assistant.backend.database.repositories import skill_repo, user_prompt_repo
from appkit_commons.database.session import get_asyncdb_session
from appkit_copilotkit_assistant.bridge import insert_chat_text
from appkit_copilotkit_assistant.models import ChatCommand
from appkit_copilotkit_assistant.state.selection import ChatSelectionState
from appkit_copilotkit_assistant.texts import SHARED_PROMPTS
from appkit_user.authentication.states import UserSession

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Prompt:
    text: str
    server_ids: list[int]
    skill_names: set[str]


async def _commands(user_id: int) -> list[ChatCommand]:
    """The user's own prompts, then the shared ones, each by name."""
    async with get_asyncdb_session() as session:
        own = await user_prompt_repo.find_latest_prompts_by_user(session, user_id)
        shared = await user_prompt_repo.find_latest_shared_prompts(session, user_id)
        mine = [
            ChatCommand(
                id=prompt.handle,
                label=prompt.handle,
                description=prompt.description or "",
                editable=True,
            )
            for prompt in own
        ]
    others = [
        ChatCommand(
            id=prompt["handle"],
            label=prompt["handle"],
            description=prompt.get("description") or "",
            group=SHARED_PROMPTS,
        )
        for prompt in shared
    ]
    return [
        *sorted(mine, key=lambda command: command.label),
        *sorted(others, key=lambda command: command.label),
    ]


async def _prompt(user_id: int, handle: str) -> _Prompt | None:
    async with get_asyncdb_session() as session:
        prompt = await user_prompt_repo.find_latest_accessible_by_handle(
            session, user_id, handle
        )
        if prompt is None:
            return None
        # A skill has one row per provider; its name joins them.
        skills = [
            await skill_repo.find_by_id(session, skill_id)
            for skill_id in prompt.skill_ids
        ]
        names = {skill.name for skill in skills if skill is not None}
        return _Prompt(prompt.prompt_text, list(prompt.mcp_server_ids), names)


class PromptPaletteState(rx.State):
    commands: list[ChatCommand] = []
    loading: bool = False
    inserting: bool = False

    @rx.event(background=True)
    async def load(self) -> None:
        """Read the user's own and the shared prompts."""
        async with self:
            user_id = await self._user_id()
            if user_id is None:
                self.commands = []
                return
            self.loading = True
        commands = None
        try:
            commands = await _commands(user_id)
        finally:
            async with self:
                self.loading = False
                if commands is not None and user_id == await self._user_id():
                    self.commands = commands

    @rx.event
    def forget(self) -> None:
        """The user logs out."""
        self.reset()

    @rx.event(background=True)
    async def use(self, handle: str) -> AsyncIterator[EventSpec]:
        """Put the prompt into the composer and switch on its tools."""
        async with self:
            user_id = await self._user_id()
            self.inserting = user_id is not None
        if user_id is None:
            return
        try:
            prompt = await _prompt(user_id, handle)
            if prompt is None:
                logger.warning("Prompt not found: user_id=%s", user_id)
                return
            async with self:
                selection = await self.get_state(ChatSelectionState)
                selection.add_tools(prompt.server_ids, prompt.skill_names)
            yield insert_chat_text(prompt.text)
        finally:
            async with self:
                self.inserting = False

    async def _user_id(self) -> int | None:
        session = await self.get_state(UserSession)
        user = await session.authenticated_user
        return user.user_id if user else None
