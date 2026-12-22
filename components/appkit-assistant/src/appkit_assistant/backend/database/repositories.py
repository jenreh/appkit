"""Repository for MCP server data access operations."""

import logging
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import inspect as sa_inspect
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from appkit_assistant.backend.database.models import (
    AssistantAIModel,
    MCPServer,
    Skill,
    SystemPrompt,
    UserPrompt,
    UserSkillSelection,
)
from appkit_auth.database import UserEntity
from appkit_commons.database.base_repository import BaseRepository

logger = logging.getLogger(__name__)


class MCPServerRepository(BaseRepository[MCPServer, AsyncSession]):
    """Repository class for MCP server database operations."""

    @property
    def model_class(self) -> type[MCPServer]:
        return MCPServer

    async def find_all_ordered_by_name(self, session: AsyncSession) -> list[MCPServer]:
        """Retrieve all MCP servers ordered by name."""
        stmt = select(MCPServer).order_by(MCPServer.name)
        result = await session.execute(stmt)
        return list(result.scalars().all())

    async def find_all_active_ordered_by_name(
        self, session: AsyncSession
    ) -> list[MCPServer]:
        """Retrieve all active MCP servers ordered by name."""
        stmt = (
            select(MCPServer)
            .where(MCPServer.active == True)  # noqa: E712
            .order_by(MCPServer.name)
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())


class SystemPromptRepository(BaseRepository[SystemPrompt, AsyncSession]):
    """Repository class for system prompt database operations.

    Implements append-only versioning with full CRUD capabilities.
    """

    @property
    def model_class(self) -> type[SystemPrompt]:
        return SystemPrompt

    async def find_all_ordered_by_version_desc(
        self, session: AsyncSession
    ) -> list[SystemPrompt]:
        """Retrieve all system prompt versions ordered by version descending."""
        stmt = select(SystemPrompt).order_by(SystemPrompt.version.desc())
        result = await session.execute(stmt)
        return list(result.scalars().all())

    async def find_latest(self, session: AsyncSession) -> SystemPrompt | None:
        """Retrieve the latest system prompt version."""
        stmt = select(SystemPrompt).order_by(SystemPrompt.version.desc()).limit(1)
        result = await session.execute(stmt)
        return result.scalars().first()

    async def create_next_version(
        self, session: AsyncSession, prompt: str, user_id: int
    ) -> SystemPrompt:
        """Neue System Prompt Version anlegen.

        Version ist fortlaufende Ganzzahl, beginnend bei 1.
        """
        stmt = select(SystemPrompt).order_by(SystemPrompt.version.desc()).limit(1)
        result = await session.execute(stmt)
        latest = result.scalars().first()
        next_version = (latest.version + 1) if latest else 1

        name = f"Version {next_version}"

        system_prompt = SystemPrompt(
            name=name,
            prompt=prompt,
            version=next_version,
            user_id=user_id,
            created_at=datetime.now(UTC),
        )
        session.add(system_prompt)
        await session.flush()
        await session.refresh(system_prompt)

        logger.debug(
            "Created system prompt version %s for user %s",
            next_version,
            user_id,
        )
        return system_prompt


class UserPromptRepository(BaseRepository[UserPrompt, AsyncSession]):
    """Repository for user prompts (single table design)."""

    @property
    def model_class(self) -> type[UserPrompt]:
        return UserPrompt

    async def find_latest_prompts_by_user(
        self, session: AsyncSession, user_id: int
    ) -> list[UserPrompt]:
        """Find latest versions of prompts owned by the user.

        Used for the sidebar list.
        """
        stmt = (
            select(UserPrompt)
            .where(
                UserPrompt.user_id == user_id,
                UserPrompt.is_latest == True,  # noqa: E712
            )
            .order_by(UserPrompt.handle)
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())

    async def find_latest_shared_prompts(
        self, session: AsyncSession, user_id: int
    ) -> list[dict[str, Any]]:
        """Find latest shared prompts (excluding own).

        Returns a list of dicts containing the prompt and the creator's name.
        """

        stmt = (
            select(UserPrompt, UserEntity.name)
            .join(UserEntity, UserPrompt.user_id == UserEntity.id)
            .where(
                UserPrompt.is_shared == True,  # noqa: E712
                UserPrompt.user_id != user_id,
                UserPrompt.is_latest == True,  # noqa: E712
            )
            .order_by(UserPrompt.handle)
        )

        result = await session.execute(stmt)
        prompts = []
        for prompt, creator_name in result:
            # A SQLAlchemy entity, not a Pydantic model: copy its columns.
            prompt_dict = {
                column.key: getattr(prompt, column.key)
                for column in sa_inspect(prompt).mapper.column_attrs
            }
            prompt_dict["creator_name"] = creator_name or "Unbekannt"
            prompt_dict["mcp_server_ids"] = list(prompt.mcp_server_ids)
            prompt_dict["skill_ids"] = list(prompt.skill_ids)
            prompts.append(prompt_dict)

        return prompts

    async def find_all_versions(
        self, session: AsyncSession, user_id: int, handle: str
    ) -> list[UserPrompt]:
        """Find all versions of a specific prompt (by handle)."""
        stmt = (
            select(UserPrompt)
            .where(UserPrompt.user_id == user_id, UserPrompt.handle == handle)
            .order_by(UserPrompt.version.desc())
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())

    async def find_latest_by_handle(
        self, session: AsyncSession, user_id: int, handle: str
    ) -> UserPrompt | None:
        """Find the latest version of a prompt by handle."""
        stmt = select(UserPrompt).where(
            UserPrompt.user_id == user_id,
            UserPrompt.handle == handle,
            UserPrompt.is_latest == True,  # noqa: E712
        )
        result = await session.execute(stmt)
        return result.scalars().first()

    async def find_latest_accessible_by_handle(
        self, session: AsyncSession, user_id: int, handle: str
    ) -> UserPrompt | None:
        """Find the latest version of a prompt accessible to the user.

        Returns the prompt if it's owned by the user OR shared by another user.
        Prefers user's own prompt if both exist with the same handle.
        """
        stmt = (
            select(UserPrompt)
            .where(
                UserPrompt.handle == handle,
                UserPrompt.is_latest == True,  # noqa: E712
                or_(
                    UserPrompt.user_id == user_id,
                    UserPrompt.is_shared == True,  # noqa: E712
                ),
            )
            # Prefer user's own prompt over shared ones
            .order_by((UserPrompt.user_id == user_id).desc())
        )
        result = await session.execute(stmt)
        return result.scalars().first()

    async def validate_handle_unique(
        self, session: AsyncSession, user_id: int, handle: str
    ) -> bool:
        """Check if a handle is unique for the user.

        Returns True if unique (safe to use), False otherwise.
        """
        existing = await self.find_latest_by_handle(session, user_id, handle)
        return existing is None

    async def create_new_prompt(
        self,
        session: AsyncSession,
        user_id: int,
        handle: str,
        description: str,
        prompt_text: str,
        is_shared: bool = False,
        mcp_server_ids: list[int] | None = None,
        skill_ids: list[int] | None = None,
    ) -> UserPrompt:
        """Create the first version of a new prompt."""
        prompt = UserPrompt(
            user_id=user_id,
            handle=handle,
            description=description,
            prompt_text=prompt_text,
            version=1,
            is_latest=True,
            is_shared=is_shared,
            mcp_server_ids=mcp_server_ids or [],
            skill_ids=skill_ids or [],
            created_at=datetime.now(UTC),
        )
        session.add(prompt)
        await session.flush()
        await session.refresh(prompt)
        return prompt

    async def create_next_version(
        self,
        session: AsyncSession,
        user_id: int,
        handle: str,
        description: str | None = None,
        prompt_text: str | None = None,
        is_shared: bool | None = None,
        mcp_server_ids: list[int] | None = None,
        skill_ids: list[int] | None = None,
    ) -> UserPrompt:
        """Create a new version for an existing prompt.

        Updates the old latest version's is_latest to False.
        Copies over values from previous version if not provided.
        """
        # 1. Get current latest
        current_latest = await self.find_latest_by_handle(session, user_id, handle)
        if not current_latest:
            raise ValueError(
                f"Prompt with handle '{handle}' not found for user {user_id}"
            )

        # 2. Update metadata on old latest (optional, but 'is_latest' MUST change)
        current_latest.is_latest = False
        session.add(current_latest)

        # 3. Prepare new values (use new if provided, else copy from old)
        new_desc = (
            description if description is not None else current_latest.description
        )
        new_text = (
            prompt_text if prompt_text is not None else current_latest.prompt_text
        )
        new_shared = is_shared if is_shared is not None else current_latest.is_shared
        new_mcp_servers = (
            mcp_server_ids
            if mcp_server_ids is not None
            else list(current_latest.mcp_server_ids)
        )
        new_skills = (
            skill_ids if skill_ids is not None else list(current_latest.skill_ids)
        )

        # 4. Create new version
        new_version = UserPrompt(
            user_id=user_id,
            handle=handle,
            description=new_desc,
            prompt_text=new_text,
            version=current_latest.version + 1,
            is_latest=True,
            is_shared=new_shared,
            mcp_server_ids=new_mcp_servers,
            skill_ids=new_skills,
            created_at=datetime.now(UTC),
        )
        session.add(new_version)
        await session.flush()
        await session.refresh(new_version)

        return new_version

    async def delete_all_versions(
        self, session: AsyncSession, user_id: int, handle: str
    ) -> bool:
        """Delete all versions of a prompt (hard delete)."""
        stmt = select(UserPrompt).where(
            UserPrompt.user_id == user_id, UserPrompt.handle == handle
        )
        result = await session.execute(stmt)
        prompts = result.scalars().all()

        if not prompts:
            return False

        for p in prompts:
            await session.delete(p)

        await session.flush()
        return True

    async def update_handle(
        self, session: AsyncSession, user_id: int, old_handle: str, new_handle: str
    ) -> bool:
        """Update handle for all versions of a prompt.

        Returns True if successful, False if no prompts found.
        """
        stmt = select(UserPrompt).where(
            UserPrompt.user_id == user_id, UserPrompt.handle == old_handle
        )
        result = await session.execute(stmt)
        prompts = list(result.scalars().all())

        if not prompts:
            return False

        for p in prompts:
            p.handle = new_handle
            session.add(p)

        await session.flush()
        return True


class SkillRepository(BaseRepository[Skill, AsyncSession]):
    """Repository for OpenAI skill database operations."""

    @property
    def model_class(self) -> type[Skill]:
        return Skill

    async def find_all_ordered_by_name(self, session: AsyncSession) -> list[Skill]:
        """Retrieve all skills ordered by name."""
        stmt = select(Skill).order_by(Skill.name)
        result = await session.execute(stmt)
        return list(result.scalars().all())

    async def find_all_active_ordered_by_name(
        self, session: AsyncSession
    ) -> list[Skill]:
        """Retrieve all active skills ordered by name."""
        stmt = (
            select(Skill)
            .where(Skill.active == True)  # noqa: E712
            .order_by(Skill.name)
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())

    async def find_by_openai_id(
        self, session: AsyncSession, openai_id: str
    ) -> Skill | None:
        """Find a skill by its OpenAI ID."""
        stmt = select(Skill).where(Skill.openai_id == openai_id)
        result = await session.execute(stmt)
        return result.scalars().first()

    async def find_all_by_api_key_hash(
        self, session: AsyncSession, api_key_hash: str
    ) -> list[Skill]:
        """Retrieve all skills for a given API key hash, ordered by name."""
        stmt = (
            select(Skill).where(Skill.api_key_hash == api_key_hash).order_by(Skill.name)
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())

    async def find_all_by_provider(
        self, session: AsyncSession, provider: str
    ) -> list[Skill]:
        """Retrieve all skills of a provider, ordered by name."""
        stmt = select(Skill).where(Skill.provider == provider).order_by(Skill.name)
        result = await session.execute(stmt)
        return list(result.scalars().all())

    async def find_by_name_and_provider(
        self, session: AsyncSession, name: str, provider: str
    ) -> Skill | None:
        """Find a skill by its name within one provider."""
        stmt = select(Skill).where(Skill.name == name, Skill.provider == provider)
        result = await session.execute(stmt)
        return result.scalars().first()

    async def find_all_by_name(self, session: AsyncSession, name: str) -> list[Skill]:
        """Retrieve every account's copy of a skill, including the bundle."""
        stmt = (
            select(Skill)
            .options(undefer(Skill.bundle))
            .where(Skill.name == name)
            .order_by(Skill.id)
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())


class UserSkillRepository(BaseRepository[UserSkillSelection, AsyncSession]):
    """Repository for user skill selection operations."""

    @property
    def model_class(self) -> type[UserSkillSelection]:
        return UserSkillSelection

    async def delete_by_skill_openai_id(
        self, session: AsyncSession, skill_openai_id: str
    ) -> int:
        """Delete all user selections for a skill (cascade cleanup)."""
        stmt = select(UserSkillSelection).where(
            UserSkillSelection.skill_openai_id == skill_openai_id
        )
        result = await session.execute(stmt)
        selections = list(result.scalars().all())
        for s in selections:
            await session.delete(s)
        await session.flush()
        return len(selections)


class AIModelRepository(BaseRepository[AssistantAIModel, AsyncSession]):
    """Repository for AI model database operations."""

    @property
    def model_class(self) -> type[AssistantAIModel]:
        return AssistantAIModel

    async def find_all_ordered_by_text(
        self, session: AsyncSession
    ) -> list[AssistantAIModel]:
        """Retrieve all AI models ordered by display text."""
        stmt = select(AssistantAIModel).order_by(AssistantAIModel.text)
        result = await session.execute(stmt)
        return list(result.scalars().all())

    async def find_all_active_ordered_by_text(
        self, session: AsyncSession
    ) -> list[AssistantAIModel]:
        """Retrieve all active models ordered by text."""
        stmt = (
            select(AssistantAIModel)
            .where(AssistantAIModel.active == True)  # noqa: E712
            .order_by(AssistantAIModel.text)
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())

    async def find_by_model_id(
        self, session: AsyncSession, model_id: str
    ) -> AssistantAIModel | None:
        """Find a model by its unique model_id string."""
        stmt = select(AssistantAIModel).where(AssistantAIModel.model_id == model_id)
        result = await session.execute(stmt)
        return result.scalars().first()

    async def find_all_skill_capable(
        self, session: AsyncSession
    ) -> list[AssistantAIModel]:
        """Retrieve all OpenAI and Gemini models that support skills."""
        stmt = (
            select(AssistantAIModel)
            .where(
                AssistantAIModel.supports_skills == True,  # noqa: E712
                AssistantAIModel.processor_type.in_(("openai", "gemini")),
            )
            .order_by(AssistantAIModel.text)
        )
        result = await session.execute(stmt)
        return list(result.scalars().all())

    async def update_active(
        self, session: AsyncSession, model_id: int, active: bool
    ) -> AssistantAIModel | None:
        """Update the active flag for a model."""
        rec = await session.get(AssistantAIModel, model_id)
        if not rec:
            return None
        rec.active = active
        session.add(rec)
        await session.flush()
        await session.refresh(rec)
        return rec

    async def update_role(
        self, session: AsyncSession, model_id: int, requires_role: str | None
    ) -> AssistantAIModel | None:
        """Update the required_role for a model."""
        rec = await session.get(AssistantAIModel, model_id)
        if not rec:
            return None
        rec.requires_role = requires_role
        session.add(rec)
        await session.flush()
        await session.refresh(rec)
        return rec


# Export instances
mcp_server_repo = MCPServerRepository()
system_prompt_repo = SystemPromptRepository()
user_prompt_repo = UserPromptRepository()
skill_repo = SkillRepository()
user_skill_repo = UserSkillRepository()
ai_model_repo = AIModelRepository()
