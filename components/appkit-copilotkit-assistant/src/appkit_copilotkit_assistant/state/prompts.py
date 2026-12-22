"""Saved prompts, offered as ``/`` commands in the composer."""

import logging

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


class PromptPaletteState(rx.State):
    commands: list[ChatCommand] = []

    @rx.event
    async def load(self) -> None:
        """Read the user's own and the shared prompts."""
        user_id = await self._user_id()
        if user_id is None:
            self.commands = []
            return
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
        self.commands = [
            *sorted(mine, key=lambda command: command.label),
            *sorted(others, key=lambda command: command.label),
        ]

    @rx.event
    def forget(self) -> None:
        """The user logs out."""
        self.reset()

    @rx.event
    async def use(self, handle: str) -> EventSpec | None:
        """Put the prompt into the composer and switch on its tools."""
        user_id = await self._user_id()
        if user_id is None:
            return None
        async with get_asyncdb_session() as session:
            prompt = await user_prompt_repo.find_latest_accessible_by_handle(
                session, user_id, handle
            )
            if prompt is None:
                logger.warning("Prompt not found: user_id=%s", user_id)
                return None
            text = prompt.prompt_text
            server_ids = list(prompt.mcp_server_ids)
            # A skill has one row per provider; its name joins them.
            skills = [
                await skill_repo.find_by_id(session, skill_id)
                for skill_id in prompt.skill_ids
            ]
            names = {skill.name for skill in skills if skill is not None}
        selection = await self.get_state(ChatSelectionState)
        selection.add_tools(server_ids, names)
        return insert_chat_text(text)

    async def _user_id(self) -> int | None:
        session = await self.get_state(UserSession)
        user = await session.authenticated_user
        return user.user_id if user else None
