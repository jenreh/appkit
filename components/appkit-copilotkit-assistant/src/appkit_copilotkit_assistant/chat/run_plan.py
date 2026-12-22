"""Turn the user's selection into what this run may really use."""

import logging
from collections.abc import Iterable
from dataclasses import dataclass

from ag_ui.core import RunAgentInput
from sqlalchemy import select
from sqlalchemy.orm import undefer

from appkit_assistant.backend.database.models import MCPServer, Skill
from appkit_assistant.backend.database.repositories import skill_repo
from appkit_assistant.backend.services.skill_availability import is_visible
from appkit_assistant.roles import ASSISTANT_WEB_SEARCH_ROLE
from appkit_auth.users import User
from appkit_commons.database.session import get_asyncdb_session
from appkit_copilotkit_assistant.chat.mcp import selected_servers
from appkit_copilotkit_assistant.chat.models import ChatModel, available_models
from appkit_copilotkit_assistant.chat.providers import RunFeatures, SkillRef
from appkit_copilotkit_assistant.chat.selection import RunSelection
from appkit_copilotkit_assistant.runtime import RunRejectedError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RunPlan:
    """The checked choices of one run. Nothing in it is shared between runs."""

    user: User
    thread_id: str
    selection: RunSelection
    model: ChatModel
    features: RunFeatures
    mcp_servers: tuple[MCPServer, ...] = ()


def _allowed(required_role: str | None, user: User) -> bool:
    return not required_role or required_role in user.roles


async def active_skills() -> list[Skill]:
    """The active skills of all providers, by name."""
    async with get_asyncdb_session() as session:
        skills = await skill_repo.find_all_active_ordered_by_name(session)
        session.expunge_all()
    return skills


def usable_skills(skills: Iterable[Skill], user: User, model: ChatModel) -> list[Skill]:
    """The skills of the model's provider account the user may use."""
    if not model.supports_skills:
        return []
    account = _SkillAccount(
        model.model_id, model.provider, model.api_key, model.base_url
    )
    return [
        skill
        for skill in skills
        if is_visible(skill, account) and _allowed(skill.required_role, user)
    ]


@dataclass(frozen=True)
class _SkillAccount:
    """A model as ``skill_availability`` wants to see it."""

    model_id: str
    processor_type: str
    api_key: str | None
    base_url: str | None


async def _selected_skills(
    user: User, model: ChatModel, wanted: tuple[int, ...]
) -> tuple[SkillRef, ...]:
    if not wanted:
        return ()
    usable = usable_skills(await active_skills(), user, model)
    offered = [skill.id for skill in usable if skill.id in wanted]
    query = select(Skill).where(Skill.id.in_(offered)).order_by(Skill.name)
    async with get_asyncdb_session() as session:
        skills = await session.scalars(query.options(undefer(Skill.bundle)))
        return tuple(
            SkillRef(s.name, s.description or "", s.openai_id, s.bundle) for s in skills
        )


async def _selected_model(user: User, model_id: str) -> ChatModel:
    for model in await available_models(user):
        if model.model_id == model_id:
            return model
    raise RunRejectedError("model_unavailable", "This model is not available")


async def plan_run(user: User, run_input: RunAgentInput) -> RunPlan:
    """Check the selection against the database and the user's roles.

    A model the user may not use refuses the run. Tools that are gone, or that
    this model cannot use, are left out: the browser may hold an old selection.

    Raises:
        RunRejectedError: If the selection or its model is not usable.
    """
    selection = RunSelection.from_props(run_input.forwarded_props)
    model = await _selected_model(user, selection.model_id)
    features = RunFeatures(
        web_search=(
            selection.web_search
            and model.supports_search
            and _allowed(ASSISTANT_WEB_SEARCH_ROLE.name, user)
        ),
        skills=await _selected_skills(user, model, selection.skill_ids),
    )
    servers = (
        await selected_servers(user, selection.mcp_server_ids)
        if model.supports_tools
        else ()
    )
    logger.debug("Planned run: thread=%s model=%s", run_input.thread_id, model.model_id)
    return RunPlan(
        user, run_input.thread_id, selection, model, features, tuple(servers)
    )
