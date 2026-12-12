"""Local-only skill provider for Gemini.

Gemini has no remote skill store, so the validated zip lives in the database
and is mounted inline into a remote environment at request time.
"""

import logging
import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from appkit_assistant.backend.database.models import Skill
from appkit_assistant.backend.database.repositories import (
    skill_repo,
    user_skill_repo,
)
from appkit_assistant.backend.services.skill_bundle import parse_skill_bundle

logger = logging.getLogger(__name__)

GEMINI_PROVIDER = "gemini"
GEMINI_KEY_PREFIX = "gemini:"


class GeminiSkillProvider:
    """Stores Gemini skill zips in the database."""

    provider = GEMINI_PROVIDER

    async def upload_skill(
        self, session: AsyncSession, file_bytes: bytes, filename: str
    ) -> Skill:
        """Validate and store a skill zip.

        A skill with an existing name keeps its key; its bundle is replaced and
        ``latest_version`` is bumped.

        Raises:
            SkillBundleError: If the zip is invalid.
        """
        info = parse_skill_bundle(file_bytes)
        now = datetime.now(UTC)

        existing = await skill_repo.find_by_name_and_provider(
            session, info.name, GEMINI_PROVIDER
        )
        if existing:
            version = str(int(existing.latest_version or "1") + 1)
            existing.description = info.description
            existing.bundle = file_bytes
            existing.bundle_sha256 = info.sha256
            existing.default_version = version
            existing.latest_version = version
            existing.last_synced = now
            session.add(existing)
            await session.flush()
            logger.info(
                "Replaced Gemini skill '%s' from %s (v%s)",
                info.name,
                filename,
                version,
            )
            return existing

        skill = Skill(
            openai_id=f"{GEMINI_KEY_PREFIX}{uuid.uuid4().hex}",
            name=info.name,
            description=info.description,
            default_version="1",
            latest_version="1",
            active=True,
            provider=GEMINI_PROVIDER,
            bundle=file_bytes,
            bundle_sha256=info.sha256,
            last_synced=now,
        )
        session.add(skill)
        await session.flush()
        logger.info("Created Gemini skill '%s' from %s", info.name, filename)
        return skill

    async def sync_all_skills(self, session: AsyncSession) -> int:
        """No remote source: return the number of stored Gemini skills."""
        return len(await skill_repo.find_all_by_provider(session, GEMINI_PROVIDER))

    async def delete_skill_full(self, session: AsyncSession, skill_id: int) -> str:
        """Delete a Gemini skill and the user selections that point at it."""
        skill = await skill_repo.find_by_id(session, skill_id)
        if not skill:
            raise ValueError("Skill not found in database.")

        name = skill.name
        await user_skill_repo.delete_by_skill_openai_id(session, skill.openai_id)
        await skill_repo.delete_by_id(session, skill_id)
        logger.info("Deleted Gemini skill: %s", name)
        return name
