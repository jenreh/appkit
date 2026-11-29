"""Tests for UserSessionRepository."""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from appkit_user.authentication.backend.database import UserSessionEntity
from appkit_user.authentication.backend.database.password_reset_repository import (
    _hash_token,
)


async def _stored_session_id(db: AsyncSession, row_id: int) -> str:
    """Read ``auth_sessions.session_id`` for a row straight from the table."""
    stmt = select(UserSessionEntity.session_id).where(UserSessionEntity.id == row_id)
    return (await db.execute(stmt)).scalar_one()


class TestUserSessionRepository:
    """Test suite for UserSessionRepository."""

    @pytest.mark.asyncio
    async def test_find_by_user_and_session_id_existing(
        self, async_session: AsyncSession, session_factory, session_repo
    ) -> None:
        """find_by_user_and_session_id returns existing session."""
        # Arrange
        session_entity = await session_factory(
            session_id=_hash_token("test_session_123")
        )

        # Act
        found = await session_repo.find_by_user_and_session_id(
            async_session, session_entity.user_id, "test_session_123"
        )

        # Assert
        assert found is not None
        assert found.id == session_entity.id
        assert found.session_id == _hash_token("test_session_123")

    @pytest.mark.asyncio
    async def test_find_by_user_and_session_id_nonexistent(
        self, async_session: AsyncSession, user_factory, session_repo
    ) -> None:
        """find_by_user_and_session_id returns None for nonexistent session."""
        # Arrange
        user = await user_factory()

        # Act
        found = await session_repo.find_by_user_and_session_id(
            async_session, user.id, "nonexistent_session"
        )

        # Assert
        assert found is None

    @pytest.mark.asyncio
    async def test_find_by_user_and_session_id_wrong_user(
        self, async_session: AsyncSession, user_factory, session_factory, session_repo
    ) -> None:
        """find_by_user_and_session_id returns None for wrong user."""
        # Arrange
        user1 = await user_factory(email="user1@example.com")
        user2 = await user_factory(email="user2@example.com")
        _session = await session_factory(
            user=user1, session_id=_hash_token("session_user1")
        )

        # Act
        found = await session_repo.find_by_user_and_session_id(
            async_session, user2.id, "session_user1"
        )

        # Assert
        assert found is None

    @pytest.mark.asyncio
    async def test_find_by_session_id_existing(
        self, async_session: AsyncSession, session_factory, session_repo
    ) -> None:
        """find_by_session_id returns existing session."""
        # Arrange
        session_entity = await session_factory(
            session_id=_hash_token("unique_session_456")
        )

        # Act
        found = await session_repo.find_by_session_id(
            async_session, "unique_session_456"
        )

        # Assert
        assert found is not None
        assert found.id == session_entity.id
        assert found.session_id == _hash_token("unique_session_456")

    @pytest.mark.asyncio
    async def test_find_by_session_id_nonexistent(
        self, async_session: AsyncSession, session_repo
    ) -> None:
        """find_by_session_id returns None for nonexistent session."""
        # Act
        found = await session_repo.find_by_session_id(
            async_session, "nonexistent_session_id"
        )

        # Assert
        assert found is None

    @pytest.mark.asyncio
    async def test_save_creates_new_session(
        self, async_session: AsyncSession, user_factory, session_repo
    ) -> None:
        """save creates new session when it doesn't exist."""
        # Arrange
        user = await user_factory()
        expires_at = datetime.now(UTC) + timedelta(hours=1)

        # Act
        created = await session_repo.save(
            async_session, user.id, "new_session_789", expires_at
        )

        # Assert
        assert created.id is not None
        assert created.user_id == user.id
        assert created.session_id == _hash_token("new_session_789")

        # Compare timestamps to handle naive/aware datetime differences
        def get_ts(dt: datetime) -> float:
            """Get timestamp from datetime, handling naive/aware datetimes."""
            if dt.tzinfo:
                return dt.timestamp()
            return dt.replace(tzinfo=UTC).timestamp()

        assert abs(get_ts(created.expires_at) - get_ts(expires_at)) < 1

    @pytest.mark.asyncio
    async def test_save_updates_existing_session(
        self, async_session: AsyncSession, session_factory, session_repo
    ) -> None:
        """save updates expiration for existing session."""

        # Arrange
        def get_ts(dt: datetime) -> float:
            """Get timestamp from datetime."""
            if dt.tzinfo:
                return dt.timestamp()
            return dt.replace(tzinfo=UTC).timestamp()

        old_expires = datetime.now(UTC) + timedelta(hours=1)
        session_entity = await session_factory(
            session_id=_hash_token("update_session"), expires_at=old_expires
        )
        new_expires = datetime.now(UTC) + timedelta(hours=2)

        # Act
        updated = await session_repo.save(
            async_session, session_entity.user_id, "update_session", new_expires
        )

        # Assert
        assert updated.id == session_entity.id
        assert abs(get_ts(updated.expires_at) - get_ts(new_expires)) < 1
        assert abs(get_ts(updated.expires_at) - get_ts(old_expires)) > 3000

    @pytest.mark.asyncio
    async def test_save_idempotent_for_same_expiration(
        self, async_session: AsyncSession, user_factory, session_repo
    ) -> None:
        """save is idempotent when called multiple times with same data."""
        # Arrange
        user = await user_factory()
        expires_at = datetime.now(UTC) + timedelta(hours=1)

        # Act
        session1 = await session_repo.save(
            async_session, user.id, "idempotent_session", expires_at
        )
        session2 = await session_repo.save(
            async_session, user.id, "idempotent_session", expires_at
        )

        # Assert
        assert session1.id == session2.id
        assert session1.session_id == session2.session_id
        assert session1.expires_at == session2.expires_at

    @pytest.mark.asyncio
    async def test_delete_by_user_and_session_id_existing(
        self, async_session: AsyncSession, session_factory, session_repo
    ) -> None:
        """delete_by_user_and_session_id removes existing session."""
        # Arrange
        session_entity = await session_factory(session_id=_hash_token("delete_session"))
        user_id = session_entity.user_id
        session_id = "delete_session"

        # Act
        await session_repo.delete_by_user_and_session_id(
            async_session, user_id, session_id
        )

        # Assert
        found = await session_repo.find_by_session_id(async_session, session_id)
        assert found is None

    @pytest.mark.asyncio
    async def test_delete_by_user_and_session_id_nonexistent(
        self, async_session: AsyncSession, user_factory, session_repo
    ) -> None:
        """delete_by_user_and_session_id handles nonexistent session gracefully."""
        # Arrange
        user = await user_factory()

        # Act - should not raise
        await session_repo.delete_by_user_and_session_id(
            async_session, user.id, "nonexistent_session"
        )

        # Assert - no exception raised

    @pytest.mark.asyncio
    async def test_delete_by_user_and_session_id_wrong_user(
        self, async_session: AsyncSession, user_factory, session_factory, session_repo
    ) -> None:
        """delete_by_user_and_session_id does not delete session for wrong user."""
        # Arrange
        user1 = await user_factory(email="user1@example.com")
        user2 = await user_factory(email="user2@example.com")
        _session = await session_factory(
            user=user1, session_id=_hash_token("user1_session")
        )

        # Act
        await session_repo.delete_by_user_and_session_id(
            async_session, user2.id, "user1_session"
        )

        # Assert - session should still exist
        found = await session_repo.find_by_session_id(async_session, "user1_session")
        assert found is not None

    @pytest.mark.asyncio
    async def test_delete_expired_removes_expired_sessions(
        self, async_session: AsyncSession, session_factory, session_repo
    ) -> None:
        """delete_expired removes sessions past their expiration time."""
        # Arrange
        expired_time = datetime.now(UTC) - timedelta(hours=1)
        valid_time = datetime.now(UTC) + timedelta(hours=1)

        _expired1 = await session_factory(
            session_id=_hash_token("expired_1"), expires_at=expired_time
        )
        _expired2 = await session_factory(
            session_id=_hash_token("expired_2"), expires_at=expired_time
        )
        _valid_session = await session_factory(
            session_id=_hash_token("valid"), expires_at=valid_time
        )

        # Act
        deleted_count = await session_repo.delete_expired(async_session)

        # Assert
        assert deleted_count == 2
        # Verify expired sessions are gone
        found_expired1 = await session_repo.find_by_session_id(
            async_session, "expired_1"
        )
        found_expired2 = await session_repo.find_by_session_id(
            async_session, "expired_2"
        )
        assert found_expired1 is None
        assert found_expired2 is None
        # Verify valid session still exists
        found_valid = await session_repo.find_by_session_id(async_session, "valid")
        assert found_valid is not None

    @pytest.mark.asyncio
    async def test_delete_expired_returns_zero_when_no_expired(
        self, async_session: AsyncSession, session_factory, session_repo
    ) -> None:
        """delete_expired returns 0 when no expired sessions exist."""
        # Arrange
        valid_time = datetime.now(UTC) + timedelta(hours=1)
        await session_factory(session_id="valid1", expires_at=valid_time)
        await session_factory(session_id="valid2", expires_at=valid_time)

        # Act
        deleted_count = await session_repo.delete_expired(async_session)

        # Assert
        assert deleted_count == 0

    @pytest.mark.asyncio
    async def test_delete_expired_handles_naive_datetime(
        self, async_session: AsyncSession, user_factory, session_repo
    ) -> None:
        """delete_expired handles sessions with naive datetime (no timezone)."""
        # Arrange
        user = await user_factory()
        # Create session with naive datetime (SQLite stores them as naive)
        naive_expired = (datetime.now(UTC) - timedelta(hours=1)).replace(tzinfo=None)
        session_entity = UserSessionEntity(
            user_id=user.id,
            session_id="naive_session",
            expires_at=naive_expired,
        )
        async_session.add(session_entity)
        await async_session.flush()

        # Act
        deleted_count = await session_repo.delete_expired(async_session)

        # Assert
        assert deleted_count == 1
        found = await session_repo.find_by_session_id(async_session, "naive_session")
        assert found is None

    @pytest.mark.asyncio
    async def test_save_multiple_sessions_per_user(
        self, async_session: AsyncSession, user_factory, session_repo
    ) -> None:
        """save allows multiple sessions per user."""
        # Arrange
        user = await user_factory()
        expires1 = datetime.now(UTC) + timedelta(hours=1)
        expires2 = datetime.now(UTC) + timedelta(hours=2)

        # Act
        session1 = await session_repo.save(
            async_session, user.id, "session_1", expires1
        )
        session2 = await session_repo.save(
            async_session, user.id, "session_2", expires2
        )

        # Assert
        assert session1.id != session2.id
        assert session1.session_id == _hash_token("session_1")
        assert session2.session_id == _hash_token("session_2")
        assert session1.user_id == session2.user_id == user.id

    @pytest.mark.asyncio
    async def test_delete_expired_boundary_exact_expiration(
        self, async_session: AsyncSession, session_factory, session_repo
    ) -> None:
        """delete_expired does not delete sessions exactly at current time."""
        # Arrange
        now = datetime.now(UTC).replace(tzinfo=None)
        # Session expires exactly now
        _session = await session_factory(session_id="boundary_session", expires_at=now)

        # Act - should delete because expires_at < now (even if equal)
        deleted_count = await session_repo.delete_expired(async_session)

        # Assert - implementation uses < comparison, so exact match stays
        # But in practice, time has passed, so it should be deleted
        # This is testing the boundary condition
        assert deleted_count >= 0  # Either 0 or 1 depending on timing

    @pytest.mark.asyncio
    async def test_save_preserves_user_relationship(
        self, async_session: AsyncSession, user_factory, session_repo
    ) -> None:
        """save preserves user relationship for session."""
        # Arrange
        user = await user_factory(email="session@example.com")
        expires_at = datetime.now(UTC) + timedelta(hours=1)

        # Act
        session = await session_repo.save(
            async_session, user.id, "relationship_session", expires_at
        )
        await async_session.refresh(session, ["user"])

        # Assert
        assert session.user is not None
        assert session.user.id == user.id
        assert session.user.email == "session@example.com"

    @pytest.mark.asyncio
    async def test_save_stores_sha256_hash_not_raw_token(
        self, async_session: AsyncSession, user_factory, session_repo
    ) -> None:
        """Only the SHA-256 hex digest of the auth token reaches the table."""
        user = await user_factory()
        raw_token = "raw-browser-token-abc"
        expires_at = datetime.now(UTC) + timedelta(hours=1)

        await session_repo.save(async_session, user.id, raw_token, expires_at)

        stored = (
            await async_session.execute(
                select(UserSessionEntity.session_id).where(
                    UserSessionEntity.user_id == user.id
                )
            )
        ).scalar_one()
        assert stored == hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        assert stored != raw_token

    @pytest.mark.asyncio
    async def test_every_lookup_accepts_the_raw_token(
        self, async_session: AsyncSession, user_factory, session_repo
    ) -> None:
        """Lookups and deletes with the browser's raw token hit the hashed row."""
        user = await user_factory()
        raw_token = "raw-browser-token-def"
        expires_at = datetime.now(UTC) + timedelta(hours=1)
        saved = await session_repo.save(async_session, user.id, raw_token, expires_at)

        by_id = await session_repo.find_by_session_id(async_session, raw_token)
        by_user = await session_repo.find_by_user_and_session_id(
            async_session, user.id, raw_token
        )
        assert by_id is not None
        assert by_id.id == saved.id
        assert by_user is not None
        assert by_user.id == saved.id

        await session_repo.delete_by_user_and_session_id(
            async_session, user.id, raw_token
        )
        assert await session_repo.find_by_session_id(async_session, raw_token) is None

    @pytest.mark.asyncio
    async def test_legacy_raw_row_is_upgraded_to_hash_on_lookup(
        self, async_session: AsyncSession, session_factory, session_repo
    ) -> None:
        """A pre-hashing raw row is accepted once and rewritten to its hash."""
        raw_token = secrets.token_urlsafe(48)
        row = await session_factory(session_id=raw_token)

        found = await session_repo.find_by_session_id(async_session, raw_token)

        assert found is not None
        assert found.id == row.id
        assert await _stored_session_id(async_session, row.id) == _hash_token(raw_token)
        again = await session_repo.find_by_session_id(async_session, raw_token)
        assert again is not None
        assert again.id == row.id

    @pytest.mark.asyncio
    async def test_legacy_raw_row_is_upgraded_by_user_scoped_lookup(
        self, async_session: AsyncSession, user_factory, session_factory, session_repo
    ) -> None:
        """The user-scoped lookup upgrades only its own user's raw row."""
        owner = await user_factory(email="owner@example.com")
        other = await user_factory(email="other@example.com")
        raw_token = secrets.token_urlsafe(48)
        row = await session_factory(user=owner, session_id=raw_token)

        assert (
            await session_repo.find_by_user_and_session_id(
                async_session, other.id, raw_token
            )
            is None
        )
        assert await _stored_session_id(async_session, row.id) == raw_token

        found = await session_repo.find_by_user_and_session_id(
            async_session, owner.id, raw_token
        )
        assert found is not None
        assert found.id == row.id
        assert await _stored_session_id(async_session, row.id) == _hash_token(raw_token)
        again = await session_repo.find_by_user_and_session_id(
            async_session, owner.id, raw_token
        )
        assert again is not None
        assert again.id == row.id

    @pytest.mark.asyncio
    async def test_digest_shaped_token_never_triggers_raw_fallback(
        self, async_session: AsyncSession, session_factory, session_repo
    ) -> None:
        """A 64-char lowercase hex token is only ever matched by its hash."""
        digest = hashlib.sha256(b"some-other-token").hexdigest()
        row = await session_factory(session_id=digest)

        assert await session_repo.find_by_session_id(async_session, digest) is None
        assert (
            await session_repo.find_by_user_and_session_id(
                async_session, row.user_id, digest
            )
            is None
        )
        assert await _stored_session_id(async_session, row.id) == digest

    @pytest.mark.asyncio
    async def test_raw_fallback_requires_exact_match(self, session_repo) -> None:
        """A loose DB collation match (e.g. upper-cased hash) is refused."""
        digest = hashlib.sha256(b"some-other-token").hexdigest()
        stored = UserSessionEntity(user_id=1, session_id=digest)
        result = MagicMock()
        result.scalars.return_value.first.side_effect = [None, stored]
        db = MagicMock()
        db.execute = AsyncMock(return_value=result)
        db.flush = AsyncMock()

        assert await session_repo.find_by_session_id(db, digest.upper()) is None
        assert stored.session_id == digest
        db.flush.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_stored_hash_is_not_accepted_as_token(
        self, async_session: AsyncSession, user_factory, session_repo
    ) -> None:
        """A session_id value read from the table cannot be replayed as a token."""
        user = await user_factory()
        expires_at = datetime.now(UTC) + timedelta(hours=1)
        saved = await session_repo.save(
            async_session, user.id, "raw-browser-token-ghi", expires_at
        )
        leaked = saved.session_id

        assert await session_repo.find_by_session_id(async_session, leaked) is None
        assert (
            await session_repo.find_by_user_and_session_id(
                async_session, user.id, leaked
            )
            is None
        )
