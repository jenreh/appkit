# ruff: noqa: ARG001, S105, S106
"""Tests for per-model skill availability across OpenAI and Google."""

import io
import zipfile
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from appkit_assistant.backend.database.repositories import skill_repo
from appkit_assistant.backend.services import skill_availability as availability
from appkit_assistant.backend.services.skill_bundle import SkillBundleError
from appkit_assistant.backend.services.skill_service import (
    compute_api_key_hash,
    get_skill_service,
)


def _model(model_id: str, processor_type: str, api_key: str | None = None) -> object:
    return SimpleNamespace(
        model_id=model_id,
        processor_type=processor_type,
        api_key=api_key,
        base_url=None,
    )


GPT = _model("gpt", "openai", "sk-a")
GPT_MINI = _model("gpt-mini", "openai", "sk-a")
FLASH = _model("flash", "gemini", "g-key")
PRO = _model("pro", "gemini", "g-key")
MODELS = [GPT, GPT_MINI, FLASH, PRO]


def _zip(name: str = "report") -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("SKILL.md", f"---\nname: {name}\ndescription: d\n---\n")
    return buffer.getvalue()


@pytest.fixture(autouse=True)
def database(async_session: AsyncSession) -> Iterator[None]:
    @asynccontextmanager
    async def _session() -> AsyncIterator[AsyncSession]:
        yield async_session
        await async_session.flush()

    with patch.object(availability, "get_asyncdb_session", _session):
        yield


@pytest.fixture
def openai_api() -> Iterator[SimpleNamespace]:
    """Fake the remote OpenAI skill store."""
    remote = {
        "id": "skill_1",
        "name": "report",
        "description": "d",
        "default_version": "1",
        "latest_version": "1",
    }
    api = SimpleNamespace(
        create=AsyncMock(return_value=dict(remote)),
        listing=AsyncMock(return_value=[]),
        retrieve=AsyncMock(return_value=dict(remote)),
        download=AsyncMock(return_value=_zip()),
        delete=AsyncMock(return_value=True),
    )
    with patch.multiple(
        get_skill_service(),
        create_skill=api.create,
        list_remote_skills=api.listing,
        retrieve_skill=api.retrieve,
        download_skill=api.download,
        delete_remote_skill=api.delete,
    ):
        yield api


async def _checked(session: AsyncSession) -> list[str]:
    skills = await skill_repo.find_all_ordered_by_name(session)
    rows = availability.build_rows(skills, MODELS)
    return rows[0].model_ids if rows else []


async def test_upload_for_both_providers(
    async_session: AsyncSession, openai_api: SimpleNamespace
) -> None:
    name, failed = await availability.publish_skill(
        _zip(), "report.zip", ["gpt", "flash"], MODELS
    )

    assert (name, failed) == ("report", [])
    assert await _checked(async_session) == ["flash", "gpt"]
    assert len(await skill_repo.find_all_by_name(async_session, "report")) == 2


async def test_upload_reports_failed_provider(
    async_session: AsyncSession, openai_api: SimpleNamespace
) -> None:
    openai_api.create.side_effect = RuntimeError("api")

    _, failed = await availability.publish_skill(
        _zip(), "report.zip", ["gpt", "flash"], MODELS
    )

    assert failed == ["gpt"]
    assert await _checked(async_session) == ["flash"]


async def test_upload_rejects_invalid_zip() -> None:
    with pytest.raises(SkillBundleError):
        await availability.publish_skill(b"no zip", "x.zip", ["gpt"], MODELS)


async def test_toggle_models_of_one_account(
    async_session: AsyncSession, openai_api: SimpleNamespace
) -> None:
    await availability.publish_skill(_zip(), "report.zip", ["flash"], MODELS)

    await availability.set_availability("report", "pro", True, MODELS)
    assert await _checked(async_session) == ["flash", "pro"]

    await availability.set_availability("report", "flash", False, MODELS)
    assert await _checked(async_session) == ["pro"]
    openai_api.create.assert_not_called()


async def test_legacy_row_is_on_every_model_of_its_account(
    async_session: AsyncSession, openai_api: SimpleNamespace
) -> None:
    session = async_session
    skill = await get_skill_service().sync_skill(session, "skill_1", api_key="sk-a")

    assert skill.model_ids is None
    assert await _checked(session) == ["gpt", "gpt-mini"]

    await availability.set_availability("report", "gpt", False, MODELS)
    assert await _checked(session) == ["gpt-mini"]


async def test_openai_skill_is_copied_to_google(
    async_session: AsyncSession, openai_api: SimpleNamespace
) -> None:
    await get_skill_service().sync_skill(async_session, "skill_1", api_key="sk-a")

    await availability.set_availability("report", "flash", True, MODELS)

    openai_api.download.assert_awaited_once()
    assert await _checked(async_session) == ["flash", "gpt", "gpt-mini"]


async def test_copy_without_a_source_zip_fails(
    async_session: AsyncSession, openai_api: SimpleNamespace
) -> None:
    await get_skill_service().sync_skill(async_session, "skill_1", api_key="gone")

    with pytest.raises(SkillBundleError):
        await availability.set_availability("report", "flash", True, MODELS)


async def test_delete_removes_every_copy(
    async_session: AsyncSession, openai_api: SimpleNamespace
) -> None:
    await availability.publish_skill(_zip(), "report.zip", ["gpt", "flash"], MODELS)

    await availability.delete_everywhere("report", MODELS)

    assert await skill_repo.find_all_by_name(async_session, "report") == []
    openai_api.delete.assert_awaited_once_with("skill_1", api_key="sk-a", base_url=None)


async def test_sync_runs_once_per_account() -> None:
    service = get_skill_service()
    with (
        patch.object(service, "sync_all_skills", AsyncMock(return_value=2)) as remote,
        patch.object(service.gemini, "sync_all_skills", AsyncMock(return_value=1)),
    ):
        total = await availability.sync_accounts([*MODELS, _model("x", "openai")])

    assert total == 3
    remote.assert_awaited_once()


def test_visibility_is_per_account() -> None:
    skill = SimpleNamespace(
        provider="openai",
        api_key_hash=compute_api_key_hash("sk-a"),
        model_ids=None,
    )

    assert availability.is_visible(skill, GPT)
    assert not availability.is_visible(skill, _model("other", "openai", "sk-b"))
    assert not availability.is_visible(skill, FLASH)
