"""Which models a skill is offered on, and copying it to their provider.

A skill is identified by its name. It has one row per account that stores it:
one per OpenAI API key and one for Google (Gemini).
"""

import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Final

from pydantic import BaseModel

from appkit_assistant.backend.database.models import Skill
from appkit_assistant.backend.database.repositories import skill_repo, user_skill_repo
from appkit_assistant.backend.services.skill_bundle import (
    SkillBundleError,
    bundle_sha256,
    parse_skill_bundle,
)
from appkit_assistant.backend.services.skill_service import (
    compute_api_key_hash,
    get_skill_service,
)
from appkit_commons.database.session import get_asyncdb_session

logger = logging.getLogger(__name__)

GEMINI: Final[str] = "gemini"
SKILL_PROVIDERS: Final[tuple[str, str]] = ("openai", GEMINI)

# A model is any object with model_id, processor_type, api_key and base_url.
Model = Any


class SkillRow(BaseModel):
    """One skill in the admin table, merged over its accounts."""

    name: str
    description: str = ""
    model_ids: list[str] = []
    required_role: str | None = None
    active: bool = True


@dataclass
class _Settings:
    """Admin settings that every copy of a skill shares."""

    required_role: str | None = None
    active: bool = True


def _key_hash(model: Model) -> str | None:
    if model.processor_type == GEMINI or not model.api_key:
        return None
    return compute_api_key_hash(model.api_key)


def _account(model: Model) -> tuple[str, str | None]:
    return model.processor_type, _key_hash(model)


def _is_stored_for(skill: Any, model: Model) -> bool:
    """Whether the skill row lives in the model's account."""
    if skill.provider != model.processor_type:
        return False
    return model.processor_type == GEMINI or skill.api_key_hash == _key_hash(model)


def is_visible(skill: Any, model: Model) -> bool:
    """Whether users of *model* are offered this skill row."""
    if skill.provider != model.processor_type:
        return False
    # An OpenAI model without its own key is offered the skills of all accounts.
    keyless = model.processor_type != GEMINI and not model.api_key
    if not (keyless or _is_stored_for(skill, model)):
        return False
    return skill.model_ids is None or model.model_id in skill.model_ids


def _visible_ids(skill: Any, models: Sequence[Model]) -> list[str]:
    return [m.model_id for m in models if is_visible(skill, m)]


def build_rows(skills: Iterable[Any], models: Sequence[Model]) -> list[SkillRow]:
    """Merge the skill rows of all accounts into one table row per name."""
    rows: dict[str, SkillRow] = {}
    for skill in skills:
        row = rows.get(skill.name)
        if row is None:
            row = rows[skill.name] = SkillRow(
                name=skill.name,
                description=skill.description or "",
                active=False,
            )
        row.active = row.active or skill.active
        row.required_role = row.required_role or skill.required_role
        row.model_ids = sorted({*row.model_ids, *_visible_ids(skill, models)})
    return list(rows.values())


async def _deploy(
    model: Model,
    bundle: bytes,
    filename: str,
    model_ids: list[str],
    settings: _Settings,
) -> None:
    """Store the skill in the model's account and set its availability."""
    service = get_skill_service()
    async with get_asyncdb_session() as session:
        if model.processor_type == GEMINI:
            skill: Skill = await service.gemini.upload_skill(session, bundle, filename)
        else:
            credentials = {"api_key": model.api_key, "base_url": model.base_url}
            result = await service.create_or_update_skill(
                session, bundle, filename, **credentials
            )
            skill = await service.sync_skill(session, result["id"], **credentials)
        skill.bundle = bundle
        skill.bundle_sha256 = bundle_sha256(bundle)
        skill.model_ids = model_ids
        skill.required_role = settings.required_role
        skill.active = settings.active


async def publish_skill(
    bundle: bytes,
    filename: str,
    selected_ids: Sequence[str],
    models: Sequence[Model],
) -> tuple[str, list[str]]:
    """Upload a skill zip to the accounts of the selected models.

    Accounts that already hold the skill get the new content as well.

    Returns:
        The skill name and the ids of the selected models whose upload failed.

    Raises:
        SkillBundleError: If the zip is invalid.
    """
    name = parse_skill_bundle(bundle).name
    async with get_asyncdb_session() as session:
        existing = await skill_repo.find_all_by_name(session, name)
        settings = (
            _Settings(existing[0].required_role, existing[0].active)
            if existing
            else _Settings()
        )
        holders = [m for m in models if any(_is_stored_for(s, m) for s in existing)]

    accounts: dict[tuple[str, str | None], list[Model]] = {}
    for model in models:
        if model.model_id in selected_ids or model in holders:
            accounts.setdefault(_account(model), []).append(model)

    failed: list[str] = []
    error: Exception | None = None
    succeeded = False
    for group in accounts.values():
        model_ids = [m.model_id for m in group if m.model_id in selected_ids]
        try:
            await _deploy(group[0], bundle, filename, model_ids, settings)
            succeeded = True
        except Exception as e:
            logger.error("Failed to upload skill '%s': %s", name, e)
            failed.extend(model_ids)
            error = e
    if error and not succeeded:
        raise error
    return name, failed


async def set_availability(
    name: str, model_id: str, enabled: bool, models: Sequence[Model]
) -> None:
    """Offer a skill on a model, or withdraw it.

    Raises:
        SkillBundleError: If the skill must be copied but has no stored zip.
    """
    model = next(m for m in models if m.model_id == model_id)
    bundle: bytes | None = None
    openai_source: tuple[str, str | None] | None = None
    settings = _Settings()

    async with get_asyncdb_session() as session:
        skills = await skill_repo.find_all_by_name(session, name)
        if not skills:
            raise ValueError("Skill not found in database.")

        if not enabled:
            for skill in skills:
                if is_visible(skill, model):
                    ids = _visible_ids(skill, models)
                    skill.model_ids = [i for i in ids if i != model_id]
            return

        stored = next((s for s in skills if _is_stored_for(s, model)), None)
        if stored:
            ids = _visible_ids(stored, models)
            stored.model_ids = list(dict.fromkeys([*ids, model_id]))
            return

        settings = _Settings(skills[0].required_role, skills[0].active)
        bundle = next((s.bundle for s in skills if s.bundle), None)
        remote = next((s for s in skills if s.provider != GEMINI), None)
        if remote:
            openai_source = remote.openai_id, remote.api_key_hash

    if bundle is None and openai_source:
        openai_id, key_hash = openai_source
        owner = next(
            (m for m in models if _account(m) == ("openai", key_hash)),
            None,
        )
        if owner:
            bundle = await get_skill_service().download_skill(
                openai_id, api_key=owner.api_key, base_url=owner.base_url
            )
    if bundle is None:
        raise SkillBundleError("Bitte das Skill-ZIP erneut hochladen.")

    await _deploy(model, bundle, f"{name}.zip", [model_id], settings)


async def delete_everywhere(name: str, models: Sequence[Model]) -> None:
    """Delete a skill from every account that stores it."""
    async with get_asyncdb_session() as session:
        copies = [
            (s.id, s.openai_id, s.provider, s.api_key_hash)
            for s in await skill_repo.find_all_by_name(session, name)
        ]

    service = get_skill_service()
    for skill_id, openai_id, provider, key_hash in copies:
        owner = next(
            (m for m in models if _account(m) == (provider, key_hash)),
            None,
        )
        if key_hash is None and provider != GEMINI:
            # Rows from before accounts were recorded: the first one with a key.
            owner = next((m for m in models if _key_hash(m)), None)
        async with get_asyncdb_session() as session:
            if provider == GEMINI:
                await service.gemini.delete_skill_full(session, skill_id)
            elif owner:
                await service.delete_skill_full(
                    session, skill_id, api_key=owner.api_key, base_url=owner.base_url
                )
            else:
                logger.warning("No model for skill %s; deleting locally", openai_id)
                await user_skill_repo.delete_by_skill_openai_id(session, openai_id)
                await skill_repo.delete_by_id(session, skill_id)


async def sync_accounts(models: Sequence[Model]) -> int:
    """Sync the skills of every account used by the models."""
    accounts = {_account(m): m for m in models}
    # A keyless sync deactivates all OpenAI rows it does not see, so it only
    # runs when no model has its own key.
    if any(provider != GEMINI and key for provider, key in accounts):
        accounts.pop(("openai", None), None)

    service = get_skill_service()
    total = 0
    for (provider, _), model in accounts.items():
        async with get_asyncdb_session() as session:
            if provider == GEMINI:
                total += await service.gemini.sync_all_skills(session)
            else:
                total += await service.sync_all_skills(
                    session, api_key=model.api_key, base_url=model.base_url
                )
    return total
