"""Model, tools and skills for the next message."""

import logging
from asyncio import gather
from collections.abc import Iterable
from typing import Any

import reflex as rx
from pydantic import BaseModel

from appkit_assistant.backend.database.models import MCPServer, Skill
from appkit_assistant.chat.mcp import available_servers
from appkit_assistant.chat.models import (
    ChatModel,
    available_models,
    default_model,
)
from appkit_assistant.chat.run_plan import active_skills, usable_skills
from appkit_assistant.chat.selection import SELECTION_PROP, RunSelection
from appkit_assistant.configuration import AssistantConfig, files_config
from appkit_assistant.roles import ASSISTANT_FILE_UPLOAD_ROLE, ASSISTANT_WEB_SEARCH_ROLE
from appkit_auth.users import User
from appkit_commons.registry import service_registry
from appkit_user.authentication.states import UserSession

logger = logging.getLogger(__name__)


class ModelOption(BaseModel):
    """What the page may know of a model: no address and no key."""

    model_id: str = ""
    label: str = ""
    supports_tools: bool = False
    supports_attachments: bool = False
    supports_search: bool = False
    supports_skills: bool = False


class ToolOption(BaseModel):
    """An MCP server or a skill in the picker."""

    id: int
    name: str
    description: str = ""


def _configured_default() -> str:
    registry = service_registry()
    if not registry.has(AssistantConfig):
        return ""
    return registry.get(AssistantConfig).default_model


def _options(rows: Iterable[MCPServer | Skill]) -> list[ToolOption]:
    return [
        ToolOption(id=row.id, name=row.name, description=row.description or "")
        for row in rows
    ]


def _toggled(ids: list[int], item: int, selected: bool) -> list[int]:
    return sorted({*ids, item}) if selected else [i for i in ids if i != item]


class ChatSelectionState(rx.State):
    """The composer's choices. The server checks them again on every run."""

    models: list[ModelOption] = []
    model_id: str = ""
    servers: list[ToolOption] = []
    server_ids: list[int] = []
    skills: list[ToolOption] = []
    skill_ids: list[int] = []
    web_search: bool = False
    may_upload: bool = False
    max_file_bytes: int = 0
    tools_tab: str = "tools"
    loading: bool = True
    _skills_by_model: dict[str, list[ToolOption]] = {}
    _waiting: RunSelection | None = None
    """The choices of a thread that was opened before the models were known."""

    @rx.var
    def model(self) -> ModelOption:
        """The selected model, or an empty one that supports nothing."""
        chosen = (m for m in self.models if m.model_id == self.model_id)
        return next(chosen, ModelOption())

    @rx.var
    def model_options(self) -> list[dict[str, str]]:
        return [{"value": m.model_id, "label": m.label} for m in self.models]

    @rx.var
    def can_send(self) -> bool:
        """A message without a model would be refused, so it waits for one."""
        return self.model_id != "" or not self.loading

    @rx.var
    def can_attach(self) -> bool:
        return self.may_upload and self.model.supports_attachments

    @rx.var
    def run_properties(self) -> dict[str, Any]:
        """What the chat sends along with every run."""
        return {
            SELECTION_PROP: {
                "model_id": self.model_id,
                "mcp_server_ids": self.server_ids,
                "skill_ids": self.skill_ids,
                "web_search": self.web_search,
            }
        }

    @rx.event(background=True)
    async def load(self) -> None:
        """Read what the user may select; keep choices that still exist."""
        async with self:
            user = await self._user()
            if user is None:
                self.reset()
                return
            self.loading = True
        try:
            # At once, because each of them waits for the database several times.
            found = await gather(
                available_models(user), available_servers(user), active_skills()
            )
        except Exception:
            async with self:
                self.loading = False
            raise
        async with self:
            current = await self._user()
            if current is not None and current.user_id == user.user_id:
                await self._offer(user, *found)

    async def _offer(
        self,
        user: User,
        models: list[ChatModel],
        servers: list[MCPServer],
        skills: list[Skill],
    ) -> None:
        self.models = [
            ModelOption.model_validate(m, from_attributes=True) for m in models
        ]
        self.servers = _options(servers)
        self._skills_by_model = {
            m.model_id: _options(usable_skills(skills, user, m)) for m in models
        }
        self.max_file_bytes = files_config().max_file_bytes
        self.may_upload = ASSISTANT_FILE_UPLOAD_ROLE.name in user.roles
        if self.model_id not in {m.model_id for m in models}:
            chosen = default_model(models, _configured_default())
            self.model_id = chosen.model_id if chosen else ""
        self._fit_to_model(user)
        self.loading = False
        if self._waiting is not None:
            await self.restore(self._waiting)

    @rx.event
    def forget(self) -> None:
        """The user logs out."""
        self.reset()

    @rx.event
    async def select_model(self, model_id: str) -> None:
        user = await self._user()
        if user is None:
            return
        self._waiting = None
        self.model_id = model_id
        self._fit_to_model(user)

    def _fit_to_model(self, user: User) -> None:
        """Drop what the model cannot use, and find its copies of the skills."""
        names = {skill.name for skill in self.skills if skill.id in self.skill_ids}
        self.skills = self._skills_by_model.get(self.model_id, [])
        self.skill_ids = [skill.id for skill in self.skills if skill.name in names]
        known = {server.id for server in self.servers}
        keep_tools = self.model.supports_tools
        self.server_ids = [i for i in self.server_ids if keep_tools and i in known]
        self.web_search = (
            self.web_search
            and self.model.supports_search
            and ASSISTANT_WEB_SEARCH_ROLE.name in user.roles
        )
        self.tools_tab = "tools"

    @rx.event
    def toggle_web_search(self) -> None:
        self.web_search = not self.web_search

    @rx.event
    def toggle_server(self, server_id: int, selected: bool) -> None:
        self.server_ids = _toggled(self.server_ids, server_id, selected)

    @rx.event
    def toggle_skill(self, skill_id: int, selected: bool) -> None:
        self.skill_ids = _toggled(self.skill_ids, skill_id, selected)

    @rx.event
    def set_tools_tab(self, tab: str) -> None:
        self.tools_tab = tab

    @rx.event
    def clear_tools(self) -> None:
        self.server_ids = []
        self.skill_ids = []

    async def restore(self, selection: RunSelection | None) -> None:
        """Continue a thread with what its last run used."""
        if self.loading and not self.models:
            self._waiting = selection
            return
        self._waiting = None
        self.server_ids = list(selection.mcp_server_ids) if selection else []
        self.skill_ids = []
        self.web_search = selection is not None and selection.web_search
        if selection is None:
            return
        if any(m.model_id == selection.model_id for m in self.models):
            await self.select_model(selection.model_id)
        offered = {skill.id for skill in self.skills}
        self.skill_ids = [i for i in selection.skill_ids if i in offered]

    async def _user(self) -> User | None:
        session = await self.get_state(UserSession)
        return await session.authenticated_user

    def add_tools(self, server_ids: list[int], skill_names: set[str]) -> None:
        """Switch on what a prompt needs, as far as it is available."""
        if self.model.supports_tools:
            known = {server.id for server in self.servers}
            self.server_ids = sorted({*self.server_ids, *(known & {*server_ids})})
        named = {skill.id for skill in self.skills if skill.name in skill_names}
        self.skill_ids = sorted({*self.skill_ids, *named})
