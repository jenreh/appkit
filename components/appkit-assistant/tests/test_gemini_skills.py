# ruff: noqa: ARG002, SLF001, S105, S106
"""Tests for provider-neutral skills: bundle validation, Gemini provider,
provider selection, admin/thread state paths and the ORM model fields."""

from __future__ import annotations

import io
import stat
import zipfile
from contextlib import asynccontextmanager
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from appkit_assistant.backend.database.models import Skill
from appkit_assistant.backend.schemas import SkillModel
from appkit_assistant.backend.services import gemini_skill_provider as gsp
from appkit_assistant.backend.services.gemini_skill_provider import (
    GeminiSkillProvider,
)
from appkit_assistant.backend.services.skill_bundle import (
    SkillBundleError,
    parse_skill_bundle,
    read_bundle_files,
)
from appkit_assistant.backend.services.skill_service import (
    OpenAISkillProvider,
    SkillService,
    get_skill_service,
)
from appkit_assistant.state.thread.skills import SkillsMixin

GOOD_MD = "---\nname: pdf-tools\ndescription: Does PDFs\n---\n# Body\n"


def _zip(files: dict[str, bytes | str], symlink: str | None = None) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for path, data in files.items():
            zf.writestr(path, data)
        if symlink:
            info = zipfile.ZipInfo(symlink)
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            zf.writestr(info, "target")
    return buf.getvalue()


# ============================================================================
# Bundle validation
# ============================================================================


class TestParseSkillBundle:
    def test_root_skill(self) -> None:
        info = parse_skill_bundle(_zip({"SKILL.md": GOOD_MD, "run.py": "x"}))
        assert (info.name, info.description) == ("pdf-tools", "Does PDFs")
        assert len(info.sha256) == 64

    def test_nested_root_and_relative_paths(self) -> None:
        data = _zip(
            {"pdf/SKILL.md": GOOD_MD, "pdf/scripts/a.py": "x", "__MACOSX/x": "y"}
        )
        assert parse_skill_bundle(data).name == "pdf-tools"
        assert dict(read_bundle_files(data)) == {
            "SKILL.md": GOOD_MD.encode(),
            "scripts/a.py": b"x",
        }

    @pytest.mark.parametrize(
        ("files", "match"),
        [
            ({"a.txt": "x"}, "genau eine"),
            ({"SKILL.md": GOOD_MD, "b/SKILL.md": GOOD_MD}, "genau eine"),
            ({"SKILL.md": "no front matter"}, "Front-Matter"),
            ({"SKILL.md": "---\nname: x\n---\n"}, "'name' und 'description'"),
            ({"SKILL.md": "---\ndescription: d\n---\n"}, "'name' und 'description'"),
            ({"SKILL.md": "---\n- a\n- b\n---\n"}, "YAML-Objekt"),
            ({"SKILL.md": "---\nname: [\n---\n"}, "kein gültiges YAML"),
            ({"SKILL.md": "---\nname: bad name!\ndescription: d\n---\n"}, "Ungültiger"),
            ({"../evil.py": "x", "SKILL.md": GOOD_MD}, "Unzulässiger Pfad"),
            ({"a/../../evil.py": "x", "SKILL.md": GOOD_MD}, "Unzulässiger Pfad"),
            ({"/abs.py": "x", "SKILL.md": GOOD_MD}, "Absoluter Pfad"),
        ],
    )
    def test_invalid(self, files: dict[str, str], match: str) -> None:
        with pytest.raises(SkillBundleError, match=match):
            parse_skill_bundle(_zip(files))

    def test_symlink_rejected(self) -> None:
        with pytest.raises(SkillBundleError, match="Symlinks"):
            parse_skill_bundle(_zip({"SKILL.md": GOOD_MD}, symlink="link"))

    def test_too_many_entries(self) -> None:
        files: dict[str, bytes | str] = {f"f{i}.txt": "x" for i in range(200)}
        files["SKILL.md"] = GOOD_MD
        with pytest.raises(SkillBundleError, match="Einträge"):
            parse_skill_bundle(_zip(files))

    def test_too_large(self) -> None:
        with pytest.raises(SkillBundleError, match="10 MB"):
            parse_skill_bundle(b"x" * (10 * 1024 * 1024 + 1))

    def test_not_a_zip(self) -> None:
        with pytest.raises(SkillBundleError, match="Ungültige ZIP"):
            parse_skill_bundle(b"not a zip")

    def test_non_utf8_skill_md(self) -> None:
        data = _zip({"SKILL.md": b"---\nname: a\n\xff\n---\n"})
        with pytest.raises(SkillBundleError, match="UTF-8"):
            parse_skill_bundle(data)


# ============================================================================
# GeminiSkillProvider
# ============================================================================


def _row(key: str, name: str, **kw: Any) -> Skill:
    return Skill(
        id=1,
        openai_id=key,
        name=name,
        provider="gemini",
        default_version="1",
        latest_version="1",
        active=True,
        **kw,
    )


def _repos() -> tuple[MagicMock, MagicMock]:
    skill_repo = MagicMock()
    skill_repo.find_by_name_and_provider = AsyncMock(return_value=None)
    skill_repo.find_all_by_provider = AsyncMock(return_value=[1, 2])
    skill_repo.find_by_id = AsyncMock()
    skill_repo.delete_by_id = AsyncMock()
    user_repo = MagicMock(delete_by_skill_openai_id=AsyncMock())
    return skill_repo, user_repo


def _session() -> MagicMock:
    session = MagicMock()
    session.flush = AsyncMock()
    return session


class TestGeminiSkillProvider:
    @pytest.mark.asyncio
    async def test_create(self) -> None:
        repo, _ = _repos()
        session = _session()
        data = _zip({"SKILL.md": GOOD_MD})
        with patch.object(gsp, "skill_repo", repo):
            skill = await GeminiSkillProvider().upload_skill(session, data, "s.zip")

        assert skill.provider == "gemini"
        assert skill.openai_id.startswith("gemini:")
        assert skill.name == "pdf-tools"
        assert skill.bundle == data
        assert skill.bundle_sha256
        assert len(skill.bundle_sha256) == 64
        assert skill.latest_version == "1"
        session.add.assert_called_once_with(skill)

    @pytest.mark.asyncio
    async def test_same_name_replaces_bundle_and_bumps_version(self) -> None:
        repo, _ = _repos()
        existing = Skill(
            openai_id="gemini:abc",
            name="pdf-tools",
            description="old",
            latest_version="2",
            default_version="2",
            provider="gemini",
            bundle=b"old",
        )
        repo.find_by_name_and_provider = AsyncMock(return_value=existing)
        data = _zip({"SKILL.md": GOOD_MD})
        with patch.object(gsp, "skill_repo", repo):
            skill = await GeminiSkillProvider().upload_skill(_session(), data, "s.zip")

        assert skill is existing
        assert skill.openai_id == "gemini:abc"
        assert (skill.latest_version, skill.default_version) == ("3", "3")
        assert skill.bundle == data
        assert skill.description == "Does PDFs"

    @pytest.mark.asyncio
    async def test_invalid_zip_not_stored(self) -> None:
        repo, _ = _repos()
        session = _session()
        with (
            patch.object(gsp, "skill_repo", repo),
            pytest.raises(SkillBundleError),
        ):
            await GeminiSkillProvider().upload_skill(session, b"junk", "s.zip")
        session.add.assert_not_called()

    @pytest.mark.asyncio
    async def test_sync_is_a_noop_returning_count(self) -> None:
        repo, _ = _repos()
        with patch.object(gsp, "skill_repo", repo):
            assert await GeminiSkillProvider().sync_all_skills(_session()) == 2

    @pytest.mark.asyncio
    async def test_delete(self) -> None:
        repo, user_repo = _repos()
        repo.find_by_id = AsyncMock(
            return_value=MagicMock(openai_id="gemini:abc", name="n")
        )
        repo.find_by_id.return_value.name = "pdf-tools"
        with (
            patch.object(gsp, "skill_repo", repo),
            patch.object(gsp, "user_skill_repo", user_repo),
        ):
            name = await GeminiSkillProvider().delete_skill_full(_session(), 5)

        assert name == "pdf-tools"
        user_repo.delete_by_skill_openai_id.assert_awaited_once()
        repo.delete_by_id.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_delete_missing(self) -> None:
        repo, _ = _repos()
        repo.find_by_id = AsyncMock(return_value=None)
        with (
            patch.object(gsp, "skill_repo", repo),
            pytest.raises(ValueError, match="not found"),
        ):
            await GeminiSkillProvider().delete_skill_full(_session(), 1)


class TestProviderSelection:
    def test_provider_for(self) -> None:
        service = SkillService()
        assert isinstance(service.provider_for("gemini"), GeminiSkillProvider)
        assert service.provider_for("openai") is service
        assert service.provider_for(None) is service
        assert isinstance(service, OpenAISkillProvider)
        assert get_skill_service().gemini is not None


class TestSkillModelFields:
    def test_orm_defaults_and_columns(self) -> None:
        cols = Skill.__table__.c
        assert cols.provider.nullable is False
        assert cols.provider.server_default.arg == "openai"
        assert cols.bundle.nullable is True
        assert cols.bundle_sha256.type.length == 64

    def test_schema_provider(self) -> None:
        assert SkillModel().provider == "openai"
        skill = Skill(
            id=1,
            openai_id="g",
            name="n",
            provider="gemini",
            default_version="1",
            latest_version="1",
            active=True,
        )
        assert SkillModel.model_validate(skill).provider == "gemini"


@asynccontextmanager
async def _db() -> Any:
    yield MagicMock()


# ============================================================================
# Thread skills mixin (Gemini)
# ============================================================================


class _Thread(SkillsMixin):
    selected_model = "g"
    available_skills_for_selection: list[SkillModel] = []
    selected_skills: list[SkillModel] = []
    temp_selected_skill_ids: list[str] = []
    skill_selection_state: dict[str, bool] = {}

    async def get_state(self, cls: Any) -> Any:
        session = MagicMock()

        async def user() -> Any:
            return MagicMock(roles=["user"])

        session.authenticated_user = user()
        return session


class TestThreadSkillsGemini:
    @pytest.mark.asyncio
    async def test_gemini_model_filters_and_remaps_selection(self) -> None:
        from appkit_assistant.state.thread import skills as skills_mod

        thread = _Thread()
        gemini = _row("gemini:1", "a")
        admin_only = _row("gemini:2", "b", required_role="admin")
        openai = _row("skill_1", "a")
        openai.provider = "openai"
        thread.selected_skills = [SkillModel.model_validate(openai)]
        repo = MagicMock(
            find_all_active_ordered_by_name=AsyncMock(
                return_value=[openai, gemini, admin_only]
            )
        )
        models = MagicMock(
            find_by_model_id=AsyncMock(
                return_value=MagicMock(
                    model_id="g", processor_type="gemini", api_key="k"
                )
            )
        )
        with (
            patch.object(skills_mod, "skill_repo", repo),
            patch.object(skills_mod, "ai_model_repo", models),
            patch.object(skills_mod, "get_asyncdb_session", _db),
        ):
            await thread.load_available_skills_for_user()

        assert [s.openai_id for s in thread.available_skills_for_selection] == [
            "gemini:1"
        ]
        assert thread.temp_selected_skill_ids == ["gemini:1"]
