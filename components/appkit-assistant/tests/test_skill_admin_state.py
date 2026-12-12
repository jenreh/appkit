# ruff: noqa: ARG002, SLF001, S105, S106
"""Tests for SkillAdminState.

Covers CRUD, sync, upload, toggle, role updates, computed vars,
and model selection helpers.
"""

from __future__ import annotations

from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from appkit_assistant.backend.schemas import AssistantAIModelConfigModel
from appkit_assistant.backend.services.skill_availability import SkillRow
from appkit_assistant.backend.services.skill_bundle import SkillBundleError
from appkit_assistant.state.skill_admin_state import SkillAdminState

_PATCH = "appkit_assistant.state.skill_admin_state"

_CV = SkillAdminState.__dict__


def _unwrap(name: str):
    entry = SkillAdminState.__dict__[name]
    return entry.fn if hasattr(entry, "fn") else entry


def _db_context(session: MagicMock | None = None):
    s = session or _mock_session()
    cm = AsyncMock()
    cm.__aenter__ = AsyncMock(return_value=s)
    cm.__aexit__ = AsyncMock(return_value=False)
    return cm


def _mock_session(**overrides: object) -> MagicMock:
    """Create a mock session with sync add/expunge_all and async commit/flush."""
    s = MagicMock()
    s.commit = AsyncMock()
    s.flush = AsyncMock()
    s.refresh = AsyncMock()
    s.execute = AsyncMock()
    s.expunge_all = MagicMock()
    for k, v in overrides.items():
        setattr(s, k, v)
    return s


def _mock_model(
    model_id: str = "gpt-4",
    text: str = "GPT-4",
    api_key: str | None = "sk-test",
    base_url: str | None = None,
):
    return AssistantAIModelConfigModel(
        model_id=model_id,
        text=text,
        api_key=api_key,
        base_url=base_url,
        processor_type="openai",
        active=True,
    )


def _mock_skill(name: str = "Skill1", active: bool = True) -> SkillRow:
    return SkillRow(name=name, description="test", active=active)


class _StubSkillAdminState:
    def __init__(self) -> None:
        self.skills: list[Any] = []
        self.available_roles: list[dict[str, str]] = []
        self.role_labels: dict[str, str] = {}
        self._skill_models: list[Any] = []
        self.model_columns: list[dict[str, str]] = []
        self.upload_model_ids: list[str] = []
        self.loading: bool = False
        self.syncing: bool = False
        self.search_filter: str = ""
        self.create_modal_open: bool = False
        self.uploading: bool = False
        self.updating_skill_name: str = ""

    set_search_filter = _unwrap("set_search_filter")
    set_available_roles = _unwrap("set_available_roles")
    toggle_upload_model = _unwrap("toggle_upload_model")
    _validate_upload = _unwrap("_validate_upload")
    _update_copies = _unwrap("_update_copies")
    load_skill_models = _unwrap("load_skill_models")
    load_skills = _unwrap("load_skills")
    load_skills_with_toast = _unwrap("load_skills_with_toast")
    sync_skills = _unwrap("sync_skills")
    handle_upload = _unwrap("handle_upload")
    set_skill_model = _unwrap("set_skill_model")
    update_skill_role = _unwrap("update_skill_role")
    delete_skill = _unwrap("delete_skill")
    toggle_skill_active = _unwrap("toggle_skill_active")
    open_create_modal = _unwrap("open_create_modal")
    close_create_modal = _unwrap("close_create_modal")


def _make_state() -> _StubSkillAdminState:
    return _StubSkillAdminState()


# ============================================================================
# Computed vars
# ============================================================================


class TestComputedVars:
    def test_filtered_skills_no_filter(self) -> None:
        state = _make_state()
        s = _mock_skill()
        state.skills = [s]
        result = _CV["filtered_skills"].fget(state)
        assert len(result) == 1

    def test_filtered_skills_with_filter(self) -> None:
        state = _make_state()
        s1 = _mock_skill(name="Alpha")
        s2 = _mock_skill(name="Beta")
        state.skills = [s1, s2]
        state.search_filter = "alp"
        result = _CV["filtered_skills"].fget(state)
        assert len(result) == 1

    def test_skill_count(self) -> None:
        state = _make_state()
        state.skills = [_mock_skill(), _mock_skill()]
        assert _CV["skill_count"].fget(state) == 2

    def test_has_skills_true(self) -> None:
        state = _make_state()
        state.skills = [_mock_skill()]
        assert _CV["has_skills"].fget(state) is True

    def test_has_skills_false(self) -> None:
        state = _make_state()
        assert _CV["has_skills"].fget(state) is False

    def test_has_skill_models_true(self) -> None:
        state = _make_state()
        state.model_columns = [{"value": "gpt-4", "label": "GPT-4"}]
        assert _CV["has_skill_models"].fget(state) is True

    def test_has_skill_models_false(self) -> None:
        state = _make_state()
        assert _CV["has_skill_models"].fget(state) is False


# ============================================================================
# Simple setters
# ============================================================================


class TestSetters:
    def test_set_search_filter(self) -> None:
        state = _make_state()
        state.set_search_filter("test")
        assert state.search_filter == "test"

    def test_set_available_roles(self) -> None:
        state = _make_state()
        roles = [{"value": "admin", "label": "Admin"}]
        labels = {"admin": "Admin"}
        state.set_available_roles(roles, labels)
        assert state.available_roles == roles
        assert state.role_labels == labels


# ============================================================================
# _validate_upload
# ============================================================================


class TestValidateUpload:
    def test_no_files(self) -> None:
        state = _make_state()
        valid, err = state._validate_upload([])
        assert valid is False
        assert "ZIP" in err

    def test_wrong_extension(self) -> None:
        state = _make_state()
        f = MagicMock()
        f.filename = "test.txt"
        valid, err = state._validate_upload([f])
        assert valid is False
        assert "ZIP" in err

    def test_valid_zip(self) -> None:
        state = _make_state()
        f = MagicMock()
        f.filename = "skill.zip"
        valid, err = state._validate_upload([f])
        assert valid is True
        assert err is None


# load_skill_models / load_skills
# ============================================================================


def _patched_repo():
    return patch(f"{_PATCH}.skill_repo")


def _patched_db():
    return patch(f"{_PATCH}.get_asyncdb_session", return_value=_db_context())


class TestLoading:
    @pytest.mark.asyncio
    async def test_load_skill_models_keeps_keys_out_of_columns(self) -> None:
        state = _make_state()
        with _patched_db(), patch(f"{_PATCH}.ai_model_repo") as repo:
            repo.find_all_skill_capable = AsyncMock(return_value=[_mock_model()])
            await state.load_skill_models()
        assert state.model_columns == [{"value": "gpt-4", "label": "GPT-4"}]
        assert state._skill_models[0].api_key == "sk-test"

    @pytest.mark.asyncio
    async def test_load_skills_error_resets_loading(self) -> None:
        state = _make_state()
        with _patched_db(), _patched_repo() as repo:
            repo.find_all_ordered_by_name = AsyncMock(side_effect=RuntimeError("db"))
            with pytest.raises(RuntimeError):
                await state.load_skills()
        assert state.loading is False

    @pytest.mark.asyncio
    async def test_load_with_toast_swallows_error(self) -> None:
        state = _make_state()
        with _patched_db(), _patched_repo() as repo:
            repo.find_all_ordered_by_name = AsyncMock(side_effect=RuntimeError("db"))
            events = [c async for c in state.load_skills_with_toast()]
        assert events


# ============================================================================
# sync / upload / availability / delete
# ============================================================================


class TestActions:
    @pytest.mark.asyncio
    @pytest.mark.parametrize("error", [None, RuntimeError("api")])
    async def test_sync(self, error: Exception | None) -> None:
        state = _make_state()
        state.load_skills = AsyncMock()
        with patch(
            f"{_PATCH}.sync_accounts", AsyncMock(return_value=3, side_effect=error)
        ):
            _ = [c async for c in state.sync_skills()]
        assert state.syncing is False

    def test_toggle_upload_model(self) -> None:
        state = _make_state()
        state.toggle_upload_model("a", True)
        state.toggle_upload_model("b", True)
        state.toggle_upload_model("a", False)
        assert state.upload_model_ids == ["b"]

    @pytest.mark.asyncio
    async def test_upload_without_model_is_rejected(self) -> None:
        state = _make_state()
        with patch(f"{_PATCH}.publish_skill", AsyncMock()) as publish:
            _ = [c async for c in state.handle_upload([])]
        publish.assert_not_called()

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("result", "modal_open"),
        [
            (("MySkill", []), False),
            (("MySkill", ["gpt-4"]), False),
            (SkillBundleError("bad"), True),
            (RuntimeError("api"), True),
        ],
    )
    async def test_upload(self, result: Any, modal_open: bool) -> None:
        state = _make_state()
        state._skill_models = [_mock_model()]
        state.upload_model_ids = ["gpt-4"]
        state.create_modal_open = True
        state.load_skills = AsyncMock()
        upload = AsyncMock()
        upload.filename = "skill.zip"
        upload.read = AsyncMock(return_value=b"zipdata")
        mock = (
            AsyncMock(side_effect=result)
            if isinstance(result, Exception)
            else AsyncMock(return_value=result)
        )
        with patch(f"{_PATCH}.publish_skill", mock):
            _ = [c async for c in state.handle_upload([upload])]
        assert state.uploading is False
        assert state.create_modal_open is modal_open

    @pytest.mark.asyncio
    @pytest.mark.parametrize("error", [None, SkillBundleError("x"), RuntimeError("x")])
    async def test_set_skill_model(self, error: Exception | None) -> None:
        state = _make_state()
        state.load_skills = AsyncMock()
        with patch(
            f"{_PATCH}.set_availability", AsyncMock(side_effect=error)
        ) as change:
            _ = [c async for c in state.set_skill_model("Skill1", "gpt-4", True)]
        change.assert_awaited_once_with("Skill1", "gpt-4", True, [])
        assert state.updating_skill_name == ""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("error", [None, RuntimeError("api")])
    async def test_delete(self, error: Exception | None) -> None:
        state = _make_state()
        state.load_skills = AsyncMock()
        with patch(
            f"{_PATCH}.delete_everywhere", AsyncMock(side_effect=error)
        ) as delete:
            events = [c async for c in state.delete_skill("Skill1")]
        delete.assert_awaited_once_with("Skill1", [])
        assert events


# ============================================================================
# role / active (applied to every account's copy)
# ============================================================================


class TestSharedSettings:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(("role", "stored"), [("admin", "admin"), ("None", None)])
    async def test_role(self, role: str, stored: str | None) -> None:
        state = _make_state()
        state.load_skills = AsyncMock()
        copies = [MagicMock(), MagicMock()]
        with _patched_db(), _patched_repo() as repo:
            repo.find_all_by_name = AsyncMock(return_value=copies)
            _ = [c async for c in state.update_skill_role("Skill1", role)]
        assert [c.required_role for c in copies] == [stored, stored]
        assert state.updating_skill_name == ""

    @pytest.mark.asyncio
    async def test_active(self) -> None:
        state = _make_state()
        state.skills = [_mock_skill()]
        copies = [MagicMock(), MagicMock()]
        with _patched_db(), _patched_repo() as repo:
            repo.find_all_by_name = AsyncMock(return_value=copies)
            _ = [c async for c in state.toggle_skill_active("Skill1", False)]
        assert [c.active for c in copies] == [False, False]
        assert state.skills[0].active is False

    @pytest.mark.asyncio
    async def test_active_error_reverts(self) -> None:
        state = _make_state()
        state.skills = [_mock_skill()]
        with _patched_db(), _patched_repo() as repo:
            repo.find_all_by_name = AsyncMock(side_effect=RuntimeError("db"))
            _ = [c async for c in state.toggle_skill_active("Skill1", False)]
        assert state.skills[0].active is True


# ============================================================================
# Modals
# ============================================================================


class TestModals:
    @pytest.mark.asyncio
    async def test_open_checks_every_model(self) -> None:
        state = _make_state()
        state.model_columns = [{"value": "a", "label": "A"}]
        _ = [c async for c in state.open_create_modal()]
        assert state.create_modal_open is True
        assert state.upload_model_ids == ["a"]

    @pytest.mark.asyncio
    async def test_close_create_modal(self) -> None:
        state = _make_state()
        state.create_modal_open = True
        _ = [c async for c in state.close_create_modal()]
        assert state.create_modal_open is False
