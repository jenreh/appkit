# ruff: noqa: ARG002, SLF001, S105, S106
"""Tests for UserState.

Covers user CRUD, search filtering, role extraction,
modal management, pagination, and auth-decorated flows.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, Iterator
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from appkit_commons.roles import Role
from appkit_commons.testing import TEST_PASSWORD
from appkit_user.authentication.backend.database import user_repo
from appkit_user.authentication.backend.models import User
from appkit_user.authentication.session_validation import (
    SessionStatus,
    SessionValidationResult,
)
from appkit_user.user_management.states.user_states import UserState

_PATCH = "appkit_user.user_management.states.user_states"
_DECORATORS = "appkit_user.authentication.decorators"

_CV = UserState.__dict__


def _unwrap(name: str):
    entry = UserState.__dict__[name]
    return entry.fn if hasattr(entry, "fn") else entry


def _user(user_id: int = 1, name: str = "Alice", email: str = "alice@x.com") -> User:
    return User(user_id=user_id, name=name, email=email, is_active=True)


def _user_entity(
    user_id: int = 1, name: str = "Alice", email: str = "alice@x.com"
) -> MagicMock:
    entity = MagicMock()
    entity.id = user_id
    entity.name = name
    entity.email = email
    entity.avatar_url = ""
    entity.is_active = True
    entity.is_admin = False
    entity.is_verified = True
    entity.needs_password_reset = False
    entity.roles = []
    return entity


class _StubUserState:
    """Plain stub for UserState."""

    def __init__(self, *, authenticated: bool = True, is_admin: bool = True) -> None:
        self.users: list[User] = []
        self.selected_user: User | None = None
        self.is_loading: bool = False
        self.available_roles: list[dict[str, str]] = []
        self.grouped_roles: dict[str, list[dict[str, str]]] = {}
        self.sorted_group_names: list[str] = []
        self.add_modal_open: bool = False
        self.edit_modal_open: bool = False
        self.search_filter: str = ""
        self.show_pending_only: bool = False
        self._authenticated = authenticated
        self._is_admin = is_admin

    async def get_state(self, cls: type) -> MagicMock:
        """LoginState as the decorators read it; the token names the caller."""
        mock = MagicMock()
        if not self._authenticated:
            mock.session_cookie = ""
        else:
            mock.session_cookie = "admin" if self._is_admin else "user"
        mock.auth_token = ""
        mock.user_id = 1
        mock.login_route = "/login"
        mock.router.url.path = "/admin/users"
        mock.terminate_session = AsyncMock()
        return mock

    set_search_filter = _unwrap("set_search_filter")
    open_add_modal = _unwrap("open_add_modal")
    close_add_modal = _unwrap("close_add_modal")
    open_edit_modal = _unwrap("open_edit_modal")
    close_edit_modal = _unwrap("close_edit_modal")
    select_user_and_open_edit = _unwrap("select_user_and_open_edit")
    set_available_roles = _unwrap("set_available_roles")
    _get_selected_roles = _unwrap("_get_selected_roles")
    _load_users = _unwrap("_load_users")
    load_users = _unwrap("load_users")
    create_user = _unwrap("create_user")
    update_user = _unwrap("update_user")
    delete_user = _unwrap("delete_user")
    approve_user = _unwrap("approve_user")
    set_show_pending_only = _unwrap("set_show_pending_only")
    select_user = _unwrap("select_user")
    user_has_role = _unwrap("user_has_role")


def _make_state(*, authenticated: bool = True, is_admin: bool = True) -> _StubUserState:
    return _StubUserState(authenticated=authenticated, is_admin=is_admin)


def _db_context():
    session = AsyncMock()
    cm = AsyncMock()
    cm.__aenter__ = AsyncMock(return_value=session)
    cm.__aexit__ = AsyncMock(return_value=False)
    return cm


def _caller(user: User | None, status: SessionStatus) -> SessionValidationResult:
    return SessionValidationResult(status, user=user)


# What the database says about the session behind each stub token.
_SESSIONS = {
    "admin": _caller(
        User(user_id=1, name="Admin", is_admin=True, is_verified=True),
        SessionStatus.VALID,
    ),
    "user": _caller(
        User(user_id=1, name="User", is_admin=False, is_verified=True),
        SessionStatus.VALID,
    ),
    "": _caller(None, SessionStatus.ABSENT),
}


@pytest.fixture(autouse=True)
def caller_session() -> Iterator[AsyncMock]:
    """Patch the session check of ``@requires_admin``."""
    with patch(f"{_DECORATORS}._VALIDATOR") as validator:
        validator.validate = AsyncMock(
            side_effect=lambda token, _user_id: _SESSIONS[token]
        )
        yield validator.validate


class TestFilteredUsers:
    def test_no_filter(self) -> None:
        state = _make_state()
        state.users = [_user(), _user(2, "Bob", "bob@x.com")]
        assert len(_CV["filtered_users"].fget(state)) == 2

    def test_filter_by_name(self) -> None:
        state = _make_state()
        state.users = [_user(), _user(2, "Bob", "bob@x.com")]
        state.search_filter = "alice"
        result = _CV["filtered_users"].fget(state)
        assert len(result) == 1
        assert result[0].name == "Alice"

    def test_filter_by_email(self) -> None:
        state = _make_state()
        state.users = [_user(), _user(2, "Bob", "bob@x.com")]
        state.search_filter = "bob@"
        assert len(_CV["filtered_users"].fget(state)) == 1

    def test_no_match(self) -> None:
        state = _make_state()
        state.users = [_user()]
        state.search_filter = "zzz"
        assert len(_CV["filtered_users"].fget(state)) == 0


class TestModals:
    def test_add_modal(self) -> None:
        state = _make_state()
        state.open_add_modal()
        assert state.add_modal_open is True
        state.close_add_modal()
        assert state.add_modal_open is False

    def test_edit_modal_clears_selection(self) -> None:
        state = _make_state()
        state.selected_user = _user()
        state.open_edit_modal()
        assert state.edit_modal_open is True
        state.close_edit_modal()
        assert state.edit_modal_open is False
        assert state.selected_user is None


class TestSetSearchFilter:
    def test_updates(self) -> None:
        state = _make_state()
        state.set_search_filter("test")
        assert state.search_filter == "test"


class TestSetAvailableRoles:
    def test_role_objects(self) -> None:
        state = _make_state()
        roles = [
            Role(name="admin", label="Admin", group="sys"),
            Role(name="user", label="User", group="app"),
        ]
        state.set_available_roles(roles)
        assert len(state.available_roles) == 2
        assert "sys" in state.sorted_group_names
        assert len(state.grouped_roles) == 2

    def test_dict_roles(self) -> None:
        state = _make_state()
        state.set_available_roles([{"name": "admin", "label": "Admin", "group": "g1"}])
        assert len(state.available_roles) == 1


class TestGetSelectedRoles:
    def test_extracts(self) -> None:
        state = _make_state()
        result = state._get_selected_roles(
            {"role_admin": "on", "role_user": "on", "name": "X", "role_off": "off"}
        )
        assert sorted(result) == ["admin", "user"]

    def test_no_roles(self) -> None:
        state = _make_state()
        assert state._get_selected_roles({"name": "X"}) == []


class TestLoadUsersInternal:
    @pytest.mark.asyncio
    async def test_loads(self) -> None:
        state = _make_state()
        entities = [_user_entity(1, "Alice"), _user_entity(2, "Bob")]
        with (
            patch(f"{_PATCH}.get_asyncdb_session", return_value=_db_context()),
            patch(f"{_PATCH}.user_repo") as mock_repo,
        ):
            mock_repo.find_all_paginated = AsyncMock(return_value=entities)
            await state._load_users()
        assert len(state.users) == 2


class TestLoadUsers:
    @pytest.mark.asyncio
    async def test_loading_flag(self) -> None:
        state = _make_state()
        with (
            patch(f"{_PATCH}.get_asyncdb_session", return_value=_db_context()),
            patch(f"{_PATCH}.user_repo") as mock_repo,
        ):
            mock_repo.find_all_paginated = AsyncMock(return_value=[])
            _ = [c async for c in state.load_users()]
        assert state.is_loading is False


class TestCreateUser:
    @pytest.mark.asyncio
    async def test_success(self) -> None:
        state = _make_state()
        state.add_modal_open = True
        form_data = {
            "name": "Bob",
            "email": "bob@x.com",
            "password": TEST_PASSWORD,
            "role_admin": "on",
        }
        with (
            patch(f"{_PATCH}.get_asyncdb_session", return_value=_db_context()),
            patch(f"{_PATCH}.user_repo") as mock_repo,
        ):
            mock_repo.create_new_user = AsyncMock()
            mock_repo.find_all_paginated = AsyncMock(return_value=[])
            _ = [c async for c in state.create_user(form_data)]
        assert state.add_modal_open is False

    @pytest.mark.asyncio
    async def test_error(self) -> None:
        state = _make_state()
        form_data = {"name": "B", "email": "b@x.com", "password": TEST_PASSWORD}
        with (
            patch(f"{_PATCH}.get_asyncdb_session", return_value=_db_context()),
            patch(f"{_PATCH}.user_repo") as mock_repo,
        ):
            mock_repo.create_new_user = AsyncMock(side_effect=RuntimeError("dup"))
            results = [c async for c in state.create_user(form_data)]
        assert state.is_loading is False
        assert len(results) > 0

    @pytest.mark.asyncio
    async def test_empty_password_stores_no_usable_password(
        self, async_session: AsyncSession
    ) -> None:
        """Leaving "Initiales Passwort" empty creates the user without a hash."""
        state = _make_state()
        state.add_modal_open = True
        form_data = {"name": "Carol", "email": "carol@x.com", "password": ""}

        @asynccontextmanager
        async def _real_session() -> AsyncGenerator[AsyncSession, None]:
            yield async_session

        with patch(f"{_PATCH}.get_asyncdb_session", _real_session):
            _ = [c async for c in state.create_user(form_data)]

        created = await user_repo.find_by_email(async_session, "carol@x.com")
        assert state.add_modal_open is False  # creation still succeeds
        assert created is not None
        assert created.needs_password_reset is True
        assert created._password is None


class TestUpdateUser:
    @pytest.mark.asyncio
    async def test_no_selected_user(self) -> None:
        state = _make_state()
        _ = [c async for c in state.update_user({"email": "x@y.com"})]
        assert state.is_loading is False

    @pytest.mark.asyncio
    async def test_success(self) -> None:
        state = _make_state()
        state.selected_user = _user()
        state.edit_modal_open = True
        form_data = {
            "name": "A",
            "email": "a@x.com",
            "password": "",
            "is_active": True,
            "is_admin": False,
            "is_verified": True,
            "role_admin": "on",
        }
        with (
            patch(f"{_PATCH}.get_asyncdb_session", return_value=_db_context()),
            patch(f"{_PATCH}.user_repo") as mock_repo,
        ):
            mock_repo.update_from_model = AsyncMock()
            mock_repo.find_all_paginated = AsyncMock(return_value=[])
            _ = [c async for c in state.update_user(form_data)]
        assert state.edit_modal_open is False

    @pytest.mark.asyncio
    async def test_error(self) -> None:
        state = _make_state()
        state.selected_user = _user()
        form_data = {
            "name": "X",
            "email": "x@y.com",
            "password": "",
            "is_active": True,
            "is_admin": False,
            "is_verified": True,
        }
        with (
            patch(f"{_PATCH}.get_asyncdb_session", return_value=_db_context()),
            patch(f"{_PATCH}.user_repo") as mock_repo,
        ):
            mock_repo.update_from_model = AsyncMock(side_effect=RuntimeError("f"))
            _ = [c async for c in state.update_user(form_data)]
        assert state.is_loading is False


class TestDeleteUser:
    @pytest.mark.asyncio
    async def test_not_found(self) -> None:
        state = _make_state()
        with (
            patch(f"{_PATCH}.get_asyncdb_session", return_value=_db_context()),
            patch(f"{_PATCH}.user_repo") as mock_repo,
        ):
            mock_repo.find_by_id = AsyncMock(return_value=None)
            _ = [c async for c in state.delete_user(99)]
        assert state.is_loading is False

    @pytest.mark.asyncio
    async def test_delete_fails(self) -> None:
        state = _make_state()
        with (
            patch(f"{_PATCH}.get_asyncdb_session", return_value=_db_context()),
            patch(f"{_PATCH}.user_repo") as mock_repo,
        ):
            mock_repo.find_by_id = AsyncMock(return_value=_user_entity())
            mock_repo.delete_by_id = AsyncMock(return_value=False)
            _ = [c async for c in state.delete_user(1)]
        assert state.is_loading is False

    @pytest.mark.asyncio
    async def test_success(self) -> None:
        state = _make_state()
        with (
            patch(f"{_PATCH}.get_asyncdb_session", return_value=_db_context()),
            patch(f"{_PATCH}.user_repo") as mock_repo,
        ):
            mock_repo.find_by_id = AsyncMock(return_value=_user_entity())
            mock_repo.delete_by_id = AsyncMock(return_value=True)
            mock_repo.find_all_paginated = AsyncMock(return_value=[])
            _ = [c async for c in state.delete_user(1)]
        assert state.is_loading is False

    @pytest.mark.asyncio
    async def test_exception(self) -> None:
        state = _make_state()
        with (
            patch(f"{_PATCH}.get_asyncdb_session", return_value=_db_context()),
            patch(f"{_PATCH}.user_repo") as mock_repo,
        ):
            mock_repo.find_by_id = AsyncMock(side_effect=RuntimeError("db"))
            _ = [c async for c in state.delete_user(1)]
        assert state.is_loading is False


class TestSelectUser:
    @pytest.mark.asyncio
    async def test_found(self) -> None:
        state = _make_state()
        with (
            patch(f"{_PATCH}.get_asyncdb_session", return_value=_db_context()),
            patch(f"{_PATCH}.user_repo") as mock_repo,
        ):
            mock_repo.find_by_id = AsyncMock(return_value=_user_entity(1, "Alice"))
            await state.select_user(1)
        assert state.selected_user is not None

    @pytest.mark.asyncio
    async def test_not_found(self) -> None:
        state = _make_state()
        with (
            patch(f"{_PATCH}.get_asyncdb_session", return_value=_db_context()),
            patch(f"{_PATCH}.user_repo") as mock_repo,
        ):
            mock_repo.find_by_id = AsyncMock(return_value=None)
            await state.select_user(99)
        assert state.selected_user is None


class TestUserHasRole:
    @pytest.mark.asyncio
    async def test_no_user(self) -> None:
        state = _make_state()
        assert await state.user_has_role("admin") is False

    @pytest.mark.asyncio
    async def test_has_role(self) -> None:
        state = _make_state()
        state.selected_user = User(
            user_id=1, name="A", email="a@x.com", roles=["admin"]
        )
        assert await state.user_has_role("admin") is True
        assert await state.user_has_role("user") is False


class TestSelectUserAndOpenEdit:
    @pytest.mark.asyncio
    async def test_opens_modal(self) -> None:
        state = _make_state()
        with (
            patch(f"{_PATCH}.get_asyncdb_session", return_value=_db_context()),
            patch(f"{_PATCH}.user_repo") as mock_repo,
        ):
            mock_repo.find_by_id = AsyncMock(return_value=_user_entity())
            await state.select_user_and_open_edit(1)
        assert state.edit_modal_open is True
        assert state.selected_user is not None


class TestAdminAuthorization:
    """Server-side admin gating: non-admins must never mutate/read user data."""

    @pytest.mark.asyncio
    async def test_create_user_denied_for_non_admin(self) -> None:
        state = _make_state(is_admin=False)
        state.add_modal_open = True
        with (
            patch(f"{_PATCH}.get_asyncdb_session", return_value=_db_context()),
            patch(f"{_PATCH}.user_repo") as mock_repo,
        ):
            mock_repo.create_new_user = AsyncMock()
            results = [
                c
                async for c in state.create_user(
                    {"name": "X", "email": "x@y.com", "password": TEST_PASSWORD}
                )
            ]
        mock_repo.create_new_user.assert_not_called()
        assert state.add_modal_open is True  # handler body never ran
        assert len(results) == 1  # only a permission toast

    @pytest.mark.asyncio
    async def test_update_user_denied_for_non_admin(self) -> None:
        state = _make_state(is_admin=False)
        state.selected_user = _user()
        with (
            patch(f"{_PATCH}.get_asyncdb_session", return_value=_db_context()),
            patch(f"{_PATCH}.user_repo") as mock_repo,
        ):
            mock_repo.update_from_model = AsyncMock()
            _ = [
                c
                async for c in state.update_user(
                    {"name": "X", "email": "x@y.com", "password": ""}
                )
            ]
        mock_repo.update_from_model.assert_not_called()

    @pytest.mark.asyncio
    async def test_delete_user_denied_for_non_admin(self) -> None:
        state = _make_state(is_admin=False)
        with (
            patch(f"{_PATCH}.get_asyncdb_session", return_value=_db_context()),
            patch(f"{_PATCH}.user_repo") as mock_repo,
        ):
            mock_repo.delete_by_id = AsyncMock()
            _ = [c async for c in state.delete_user(1)]
        mock_repo.delete_by_id.assert_not_called()

    @pytest.mark.asyncio
    async def test_select_user_denied_for_non_admin(self) -> None:
        state = _make_state(is_admin=False)
        with (
            patch(f"{_PATCH}.get_asyncdb_session", return_value=_db_context()),
            patch(f"{_PATCH}.user_repo") as mock_repo,
        ):
            mock_repo.find_by_id = AsyncMock(return_value=_user_entity())
            await state.select_user(1)
        mock_repo.find_by_id.assert_not_called()
        assert state.selected_user is None


def _pending(user_id: int = 3, name: str = "Neu", email: str = "neu@x.com") -> User:
    return User(user_id=user_id, name=name, email=email, is_verified=False)


def _verified(user_id: int = 1, name: str = "Alice", email: str = "a@x.com") -> User:
    return User(user_id=user_id, name=name, email=email, is_verified=True)


class TestPendingFilter:
    def test_set_show_pending_only(self) -> None:
        state = _make_state()
        state.set_show_pending_only(True)
        assert state.show_pending_only is True

    def test_pending_only_hides_approved_users(self) -> None:
        state = _make_state()
        state.users = [_verified(), _pending()]
        state.show_pending_only = True

        result = _CV["filtered_users"].fget(state)

        assert [u.user_id for u in result] == [3]

    def test_pending_only_combines_with_search(self) -> None:
        state = _make_state()
        state.users = [_pending(3, "Neu"), _pending(4, "Bob", "bob@x.com")]
        state.show_pending_only = True
        state.search_filter = "bob"

        assert [u.user_id for u in _CV["filtered_users"].fget(state)] == [4]

    def test_pending_count(self) -> None:
        state = _make_state()
        state.users = [_verified(), _pending(3), _pending(4)]

        assert _CV["pending_count"].fget(state) == 2


class TestApproveUser:
    @pytest.mark.asyncio
    async def test_approves_and_reloads(self) -> None:
        state = _make_state()
        with (
            patch(f"{_PATCH}.get_asyncdb_session", return_value=_db_context()),
            patch(f"{_PATCH}.user_repo") as mock_repo,
        ):
            mock_repo.approve = AsyncMock(return_value=_user_entity(3))
            mock_repo.find_all_paginated = AsyncMock(return_value=[])
            _ = [c async for c in state.approve_user(3)]

        mock_repo.approve.assert_awaited_once()
        assert mock_repo.approve.await_args.args[1] == 3
        mock_repo.find_all_paginated.assert_awaited_once()
        assert state.is_loading is False

    @pytest.mark.asyncio
    async def test_unknown_user(self) -> None:
        state = _make_state()
        with (
            patch(f"{_PATCH}.get_asyncdb_session", return_value=_db_context()),
            patch(f"{_PATCH}.user_repo") as mock_repo,
        ):
            mock_repo.approve = AsyncMock(return_value=None)
            mock_repo.find_all_paginated = AsyncMock(return_value=[])
            _ = [c async for c in state.approve_user(99)]

        mock_repo.find_all_paginated.assert_not_called()
        assert state.is_loading is False

    @pytest.mark.asyncio
    async def test_error_is_reported(self) -> None:
        state = _make_state()
        with (
            patch(f"{_PATCH}.get_asyncdb_session", return_value=_db_context()),
            patch(f"{_PATCH}.user_repo") as mock_repo,
        ):
            mock_repo.approve = AsyncMock(side_effect=RuntimeError("db"))
            events = [c async for c in state.approve_user(3)]

        assert state.is_loading is False
        assert events[-1] is not None

    @pytest.mark.asyncio
    async def test_denied_for_non_admin(self) -> None:
        state = _make_state(is_admin=False)
        with (
            patch(f"{_PATCH}.get_asyncdb_session", return_value=_db_context()),
            patch(f"{_PATCH}.user_repo") as mock_repo,
        ):
            mock_repo.approve = AsyncMock()
            _ = [c async for c in state.approve_user(3)]

        mock_repo.approve.assert_not_called()

    @pytest.mark.asyncio
    async def test_denied_when_the_admin_session_was_revoked(
        self, caller_session: AsyncMock
    ) -> None:
        # The cached authenticated_user still says admin; the database does not.
        state = _make_state()
        caller_session.side_effect = None
        caller_session.return_value = _caller(None, SessionStatus.ABSENT)
        with (
            patch(f"{_PATCH}.get_asyncdb_session", return_value=_db_context()),
            patch(f"{_PATCH}.user_repo") as mock_repo,
        ):
            mock_repo.approve = AsyncMock()
            _ = [c async for c in state.approve_user(3)]

        mock_repo.approve.assert_not_called()
