"""Tests for session revocation in UserRepository.update_from_model."""

from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from appkit_commons.testing import TEST_PASSWORD
from appkit_user.authentication.backend.database import (
    UserEntity,
    UserSessionEntity,
)
from appkit_user.authentication.backend.models import UserCreate


def _admin_edit(user: UserEntity, **changes: Any) -> UserCreate:
    """Build the edit-dialog payload: the user's current values plus changes."""
    fields: dict[str, Any] = {
        "user_id": user.id,
        "name": user.name,
        "email": user.email,
        "avatar_url": user.avatar_url or "",
        "is_verified": user.is_verified,
        "is_admin": user.is_admin,
        "is_active": user.is_active,
        "needs_password_reset": user.needs_password_reset,
        "roles": list(user.roles),
        "password": "",
    }
    fields.update(changes)
    return UserCreate(**fields)


async def _session_count(db: AsyncSession, user_id: int) -> int:
    result = await db.execute(
        select(func.count())
        .select_from(UserSessionEntity)
        .where(UserSessionEntity.user_id == user_id)
    )
    return result.scalar_one()


class TestUpdateFromModelSessionRevocation:
    """Admin edits that reduce access revoke the target user's sessions."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("initial", "changes"),
        [
            pytest.param({}, {"password": f"{TEST_PASSWORD}-new"}, id="password"),
            pytest.param({"is_active": True}, {"is_active": False}, id="deactivate"),
            pytest.param({"is_admin": True}, {"is_admin": False}, id="demote_admin"),
            pytest.param(
                {"roles": ["user", "editor"]}, {"roles": ["user"]}, id="remove_role"
            ),
            pytest.param(
                {"roles": ["assistant", "image_generator"]},
                {"roles": ["assistant"]},
                id="remove_one_of_two_roles",
            ),
            pytest.param(
                {"roles": ["assistant"]}, {"roles": []}, id="remove_last_role"
            ),
        ],
    )
    async def test_access_reducing_edit_revokes_target_sessions(
        self,
        async_session: AsyncSession,
        user_factory,
        session_factory,
        user_repository,
        initial: dict[str, Any],
        changes: dict[str, Any],
    ) -> None:
        """Password reset, deactivation and demotion drop the target's sessions."""
        # Arrange
        target = await user_factory(**initial)
        bystander = await user_factory()
        await session_factory(user=target)
        await session_factory(user=target)
        await session_factory(user=bystander)
        # Load the sessions relationship, as find_by_id does in production.
        await async_session.refresh(target)
        assert len(target.sessions) == 2

        # Act
        updated = await user_repository.update_from_model(
            async_session, _admin_edit(target, **changes)
        )
        await async_session.flush()

        # Assert
        assert updated is not None
        assert updated.sessions == []
        assert await _session_count(async_session, target.id) == 0
        assert await _session_count(async_session, bystander.id) == 1

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("initial", "changes"),
        [
            pytest.param({}, {"name": "Renamed User"}, id="rename"),
            pytest.param({"is_admin": False}, {"is_admin": True}, id="promote_admin"),
            pytest.param(
                {"roles": ["assistant"]},
                {"roles": ["assistant", "image_generator"]},
                id="add_role",
            ),
            pytest.param(
                {"roles": ["user"]}, {"roles": ["assistant"]}, id="first_role_grant"
            ),
            pytest.param(
                {"roles": ["user"]},
                {"roles": ["assistant", "image_generator"]},
                id="first_roles_grant",
            ),
            pytest.param(
                {"roles": ["user"]}, {"roles": []}, id="default_role_unchanged"
            ),
            pytest.param({"is_active": False}, {"is_active": True}, id="reactivate"),
        ],
    )
    async def test_non_reducing_edit_keeps_sessions(
        self,
        async_session: AsyncSession,
        user_factory,
        session_factory,
        user_repository,
        initial: dict[str, Any],
        changes: dict[str, Any],
    ) -> None:
        """A plain edit or a promotion must not log the user out."""
        # Arrange
        target = await user_factory(**initial)
        await session_factory(user=target)
        await async_session.refresh(target)

        # Act
        updated = await user_repository.update_from_model(
            async_session, _admin_edit(target, **changes)
        )
        await async_session.flush()

        # Assert
        assert updated is not None
        assert await _session_count(async_session, target.id) == 1
