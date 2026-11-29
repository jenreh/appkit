"""Tests for UserRepository."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from appkit_commons.testing import TEST_PASSWORD
from appkit_user.authentication.backend.database import OAuthAccountEntity, UserEntity
from appkit_user.authentication.backend.database.user_repository import (
    DefaultUserRoles,
    get_current_utc_time,
    get_expiration_time,
    get_name_from_email,
    normalize_scope,
)
from appkit_user.authentication.backend.models import UserCreate


class TestHelperFunctions:
    """Test suite for helper functions."""

    def test_get_current_utc_time(self) -> None:
        """get_current_utc_time returns UTC datetime."""
        # Act
        result = get_current_utc_time()

        # Assert
        assert result.tzinfo == UTC
        assert isinstance(result, datetime)

    def test_get_expiration_time(self) -> None:
        """get_expiration_time calculates correct expiration."""
        # Arrange
        duration_seconds = 3600  # 1 hour
        before = datetime.now(UTC)

        # Act
        result = get_expiration_time(duration_seconds)

        # Assert
        after = datetime.now(UTC)
        assert result.tzinfo == UTC
        # Should be roughly 1 hour from the calculation point
        # The function resets seconds/microseconds, so we check the result is in range
        time_diff_from_before = (result - before).total_seconds()
        time_diff_from_after = (result - after).total_seconds()
        # Should be between ~59:00 and ~60:59 seconds difference
        assert 3540 <= time_diff_from_before <= 3720  # 59-61 minutes
        assert 3540 <= time_diff_from_after <= 3720

    def test_normalize_scope_from_list(self) -> None:
        """normalize_scope converts list to space-separated string."""
        # Act
        result = normalize_scope(["read:user", "user:email", "repo"])

        # Assert
        assert result == "read:user user:email repo"

    def test_normalize_scope_from_string(self) -> None:
        """normalize_scope preserves string as-is."""
        # Act
        result = normalize_scope("read:user user:email")

        # Assert
        assert result == "read:user user:email"

    def test_normalize_scope_from_none(self) -> None:
        """normalize_scope returns None for None input."""
        # Act
        result = normalize_scope(None)

        # Assert
        assert result is None

    def test_get_name_from_email_with_fallback(self) -> None:
        """get_name_from_email returns fallback name when provided."""
        # Act
        result = get_name_from_email("user@example.com", "John Doe")

        # Assert
        assert result == "John Doe"

    def test_get_name_from_email_extract_from_email(self) -> None:
        """get_name_from_email extracts username from email when no fallback."""
        # Act
        result = get_name_from_email("john.doe@example.com", None)

        # Assert
        assert result == "john.doe"

    def test_get_name_from_email_with_empty_fallback(self) -> None:
        """get_name_from_email extracts from email when fallback is empty."""
        # Act
        result = get_name_from_email("alice@test.com", "")

        # Assert
        assert result == "alice"

    def test_get_name_from_email_with_whitespace_fallback(self) -> None:
        """get_name_from_email extracts from email when fallback is whitespace."""
        # Act
        result = get_name_from_email("bob@test.com", "   ")

        # Assert
        assert result == "bob"


class TestUserRepository:
    """Test suite for UserRepository."""

    @pytest.mark.asyncio
    async def test_find_by_email_existing_user(
        self, async_session: AsyncSession, user_factory, user_repository
    ) -> None:
        """find_by_email returns existing user."""
        # Arrange
        user = await user_factory(email="find@example.com")

        # Act
        found = await user_repository.find_by_email(async_session, "find@example.com")

        # Assert
        assert found is not None
        assert found.id == user.id
        assert found.email == "find@example.com"

    @pytest.mark.asyncio
    async def test_find_by_email_nonexistent_user(
        self, async_session: AsyncSession, user_repository
    ) -> None:
        """find_by_email returns None for nonexistent user."""
        # Act
        found = await user_repository.find_by_email(
            async_session, "nonexistent@example.com"
        )

        # Assert
        assert found is None

    @pytest.mark.asyncio
    async def test_find_by_email_and_password_success(
        self, async_session: AsyncSession, user_with_password_factory, user_repository
    ) -> None:
        """find_by_email_and_password returns user with correct credentials."""
        # Arrange
        password = TEST_PASSWORD
        user = await user_with_password_factory(
            email="login@example.com", password=password
        )

        # Act
        found = await user_repository.find_by_email_and_password(
            async_session, "login@example.com", password
        )

        # Assert
        assert found is not None
        assert found.id == user.id

    @pytest.mark.asyncio
    async def test_find_by_email_and_password_wrong_password(
        self, async_session: AsyncSession, user_with_password_factory, user_repository
    ) -> None:
        """find_by_email_and_password returns None for wrong password."""
        # Arrange
        await user_with_password_factory(
            email="wrong@example.com", password=TEST_PASSWORD
        )

        # Act
        found = await user_repository.find_by_email_and_password(
            async_session, "wrong@example.com", f"{TEST_PASSWORD}-wrong"
        )

        # Assert
        assert found is None

    @pytest.mark.asyncio
    async def test_find_by_email_and_password_inactive_user(
        self, async_session: AsyncSession, user_with_password_factory, user_repository
    ) -> None:
        """find_by_email_and_password returns None for inactive user."""
        # Arrange
        await user_with_password_factory(
            email="inactive@example.com", password=TEST_PASSWORD, is_active=False
        )

        # Act
        found = await user_repository.find_by_email_and_password(
            async_session, "inactive@example.com", TEST_PASSWORD
        )

        # Assert
        assert found is None

    @pytest.mark.asyncio
    async def test_find_by_email_and_password_unverified_user(
        self, async_session: AsyncSession, user_with_password_factory, user_repository
    ) -> None:
        """find_by_email_and_password returns None for unverified user."""
        # Arrange
        await user_with_password_factory(
            email="unverified@example.com", password=TEST_PASSWORD, is_verified=False
        )

        # Act
        found = await user_repository.find_by_email_and_password(
            async_session, "unverified@example.com", TEST_PASSWORD
        )

        # Assert
        assert found is None

    @pytest.mark.asyncio
    async def test_get_login_status_by_credentials_success(
        self, async_session: AsyncSession, user_with_password_factory, user_repository
    ) -> None:
        """get_login_status_by_credentials returns user and success status."""
        # Arrange
        password = TEST_PASSWORD
        user = await user_with_password_factory(
            email="status@example.com", password=password
        )

        # Act
        found_user, status = await user_repository.get_login_status_by_credentials(
            async_session, "status@example.com", password
        )

        # Assert
        assert found_user is not None
        assert found_user.id == user.id
        assert status == "success"

    @pytest.mark.asyncio
    async def test_get_login_status_by_credentials_invalid(
        self, async_session: AsyncSession, user_with_password_factory, user_repository
    ) -> None:
        """get_login_status_by_credentials returns invalid_credentials status."""
        # Arrange
        await user_with_password_factory(
            email="invalid@example.com", password=TEST_PASSWORD
        )

        # Act
        found_user, status = await user_repository.get_login_status_by_credentials(
            async_session, "invalid@example.com", f"{TEST_PASSWORD}-wrong"
        )

        # Assert
        assert found_user is None
        assert status == "invalid_credentials"

    @pytest.mark.asyncio
    async def test_get_login_status_by_credentials_unknown_email_hashes_dummy(
        self, async_session: AsyncSession, user_repository
    ) -> None:
        """An unknown email still runs a password hash check (no timing oracle)."""
        from unittest.mock import patch

        from appkit_user.authentication.backend.database.user_repository import (
            _dummy_password_hash,
            check_password_hash,
        )

        # Arrange
        with patch(
            "appkit_user.authentication.backend.database.user_repository"
            ".check_password_hash",
            wraps=check_password_hash,
        ) as check_mock:
            # Act
            found_user, status = await user_repository.get_login_status_by_credentials(
                async_session, "nobody@example.com", TEST_PASSWORD
            )

        # Assert
        assert found_user is None
        assert status == "invalid_credentials"
        check_mock.assert_called_once_with(_dummy_password_hash(), TEST_PASSWORD)

    @pytest.mark.asyncio
    async def test_dummy_password_hash_matches_stored_hash_method(
        self, user_with_password_factory
    ) -> None:
        """The dummy hash uses the same algorithm and parameters as real hashes."""
        from appkit_user.authentication.backend.database.user_repository import (
            _dummy_password_hash,
        )

        # Arrange
        user = await user_with_password_factory(email="method@example.com")

        # Act
        dummy_method = _dummy_password_hash().split("$")[0]

        # Assert
        assert dummy_method == user._password.split("$")[0]

    @pytest.mark.asyncio
    async def test_get_login_status_by_credentials_inactive(
        self, async_session: AsyncSession, user_with_password_factory, user_repository
    ) -> None:
        """get_login_status_by_credentials returns inactive status."""
        # Arrange
        await user_with_password_factory(
            email="inactive@example.com", password=TEST_PASSWORD, is_active=False
        )

        # Act
        found_user, status = await user_repository.get_login_status_by_credentials(
            async_session, "inactive@example.com", TEST_PASSWORD
        )

        # Assert
        assert found_user is None
        assert status == "inactive"

    @pytest.mark.asyncio
    async def test_get_login_status_by_credentials_not_verified(
        self, async_session: AsyncSession, user_with_password_factory, user_repository
    ) -> None:
        """get_login_status_by_credentials returns not_verified status."""
        # Arrange
        await user_with_password_factory(
            email="notverified@example.com", password=TEST_PASSWORD, is_verified=False
        )

        # Act
        found_user, status = await user_repository.get_login_status_by_credentials(
            async_session, "notverified@example.com", TEST_PASSWORD
        )

        # Assert
        assert found_user is None
        assert status == "not_verified"

    @pytest.mark.asyncio
    async def test_validate_user_for_login_success(
        self, user_factory, user_repository
    ) -> None:
        """validate_user_for_login returns success for valid user."""
        # Arrange
        user = await user_factory(is_active=True, is_verified=True)

        # Act
        can_login, status = user_repository.validate_user_for_login(user)

        # Assert
        assert can_login is True
        assert status == "success"

    @pytest.mark.asyncio
    async def test_validate_user_for_login_inactive(
        self, user_factory, user_repository
    ) -> None:
        """validate_user_for_login returns inactive status."""
        # Arrange
        user = await user_factory(is_active=False, is_verified=True)

        # Act
        can_login, status = user_repository.validate_user_for_login(user)

        # Assert
        assert can_login is False
        assert status == "inactive"

    @pytest.mark.asyncio
    async def test_validate_user_for_login_not_verified(
        self, user_factory, user_repository
    ) -> None:
        """validate_user_for_login returns not_verified status."""
        # Arrange
        user = await user_factory(is_active=True, is_verified=False)

        # Act
        can_login, status = user_repository.validate_user_for_login(user)

        # Assert
        assert can_login is False
        assert status == "not_verified"

    @pytest.mark.asyncio
    async def test_validate_and_raise_for_oauth_login_inactive_raises(
        self, user_factory, user_repository
    ) -> None:
        """_validate_and_raise_for_oauth_login raises ValueError for inactive user."""
        # Arrange
        user = await user_factory(is_active=False, is_verified=True)

        # Act & Assert
        with pytest.raises(ValueError, match="Your account has been deactivated"):
            await user_repository._validate_and_raise_for_oauth_login(user)  # noqa: SLF001

    @pytest.mark.asyncio
    async def test_validate_and_raise_for_oauth_login_lets_pending_user_in(
        self, user_factory, user_repository
    ) -> None:
        """An unverified user awaits approval and is fenced, not rejected."""
        user = await user_factory(is_active=True, is_verified=False)

        await user_repository._validate_and_raise_for_oauth_login(user)  # noqa: SLF001

    @pytest.mark.asyncio
    async def test_validate_and_raise_for_oauth_login_success(
        self, user_factory, user_repository
    ) -> None:
        """_validate_and_raise_for_oauth_login does not raise for valid user."""
        # Arrange
        user = await user_factory(is_active=True, is_verified=True)

        # Act & Assert - should not raise
        await user_repository._validate_and_raise_for_oauth_login(user)  # noqa: SLF001

    @pytest.mark.asyncio
    async def test_create_new_user(
        self, async_session: AsyncSession, user_repository
    ) -> None:
        """create_new_user creates user with correct fields."""
        # Arrange
        user_create = UserCreate(
            email="new@example.com",
            name="New User",
            password=TEST_PASSWORD,
            is_verified=True,
            is_admin=False,
            is_active=True,
        )

        # Act
        created = await user_repository.create_new_user(async_session, user_create)

        # Assert
        assert created.id is not None
        assert created.email == "new@example.com"
        assert created.name == "New User"
        assert created.is_verified is True
        assert created.is_admin is False
        assert created.is_active is True
        assert created.check_password(TEST_PASSWORD) is True

    @pytest.mark.asyncio
    async def test_create_new_user_extracts_name_from_email(
        self, async_session: AsyncSession, user_repository
    ) -> None:
        """create_new_user extracts name from email when not provided."""
        # Arrange
        user_create = UserCreate(email="extracted@example.com", password=TEST_PASSWORD)

        # Act
        created = await user_repository.create_new_user(async_session, user_create)

        # Assert
        assert created.name == "extracted"

    @pytest.mark.asyncio
    async def test_create_new_user_assigns_default_role(
        self, async_session: AsyncSession, user_repository
    ) -> None:
        """create_new_user assigns default USER role when not specified."""
        # Arrange
        user_create = UserCreate(email="role@example.com", password=TEST_PASSWORD)

        # Act
        created = await user_repository.create_new_user(async_session, user_create)

        # Assert
        assert DefaultUserRoles.USER in created.roles

    @pytest.mark.asyncio
    async def test_create_new_user_empty_password_stores_no_hash(
        self, async_session: AsyncSession, user_repository
    ) -> None:
        """An empty initial password stores no hash, so "" cannot log in."""
        # Arrange
        user_create = UserCreate(
            email="nopass@example.com",
            password="",
            is_verified=True,
            is_active=True,
            needs_password_reset=True,
        )

        # Act
        created = await user_repository.create_new_user(async_session, user_create)

        # Assert
        assert created._password is None  # noqa: SLF001
        try:
            found_user, status = await user_repository.get_login_status_by_credentials(
                async_session, "nopass@example.com", ""
            )
        except AttributeError:
            # A missing hash makes check_password raise; the login handler
            # turns that into a generic failure, never a successful login.
            found_user, status = None, "error"
        assert found_user is None
        assert status != "success"

    @pytest.mark.asyncio
    async def test_update_from_model(
        self, async_session: AsyncSession, user_factory, user_repository
    ) -> None:
        """update_from_model updates existing user."""
        # Arrange
        user = await user_factory(email="old@example.com", name="Old Name")
        user_update = UserCreate(
            user_id=user.id,
            email="updated@example.com",
            name="Updated Name",
            is_verified=False,
        )

        # Act
        updated = await user_repository.update_from_model(async_session, user_update)

        # Assert
        assert updated is not None
        assert updated.id == user.id
        assert updated.email == "updated@example.com"
        assert updated.name == "Updated Name"
        assert updated.is_verified is False

    @pytest.mark.asyncio
    async def test_update_from_model_nonexistent_user(
        self, async_session: AsyncSession, user_repository
    ) -> None:
        """update_from_model returns None for nonexistent user."""
        # Arrange
        user_update = UserCreate(
            user_id=99999, email="nonexistent@example.com", password=TEST_PASSWORD
        )

        # Act
        result = await user_repository.update_from_model(async_session, user_update)

        # Assert
        assert result is None

    @pytest.mark.asyncio
    async def test_update_from_model_updates_password(
        self, async_session: AsyncSession, user_with_password_factory, user_repository
    ) -> None:
        """update_from_model updates password when provided."""
        # Arrange
        user = await user_with_password_factory(
            email="pass@example.com", password=TEST_PASSWORD
        )
        user_update = UserCreate(
            user_id=user.id, email="pass@example.com", password=f"{TEST_PASSWORD}-new"
        )

        # Act
        updated = await user_repository.update_from_model(async_session, user_update)

        # Assert
        assert updated is not None
        assert updated.check_password(f"{TEST_PASSWORD}-new") is True
        assert updated.check_password(TEST_PASSWORD) is False

    @pytest.mark.asyncio
    async def test_update_password_success(
        self, async_session: AsyncSession, user_with_password_factory, user_repository
    ) -> None:
        """update_password changes password successfully."""
        # Arrange
        old_password = TEST_PASSWORD
        new_password = f"{TEST_PASSWORD}-new"
        user = await user_with_password_factory(password=old_password)

        # Act
        updated = await user_repository.update_password(
            async_session, user.id, new_password, old_password
        )

        # Assert
        assert updated is not None
        assert updated.check_password(new_password) is True
        assert updated.check_password(old_password) is False

    @pytest.mark.asyncio
    async def test_update_password_wrong_old_password_raises(
        self, async_session: AsyncSession, user_with_password_factory, user_repository
    ) -> None:
        """update_password raises ValueError for incorrect old password."""
        # Arrange
        user = await user_with_password_factory(password=TEST_PASSWORD)

        # Act & Assert
        with pytest.raises(ValueError, match="Old password is incorrect"):
            await user_repository.update_password(
                async_session, user.id, f"{TEST_PASSWORD}-new", f"{TEST_PASSWORD}-wrong"
            )

    @pytest.mark.asyncio
    async def test_update_password_nonexistent_user(
        self, async_session: AsyncSession, user_repository
    ) -> None:
        """update_password returns None for nonexistent user."""
        # Act
        result = await user_repository.update_password(
            async_session, 99999, f"{TEST_PASSWORD}-new", TEST_PASSWORD
        )

        # Assert
        assert result is None

    @pytest.mark.asyncio
    async def test_find_all_paginated(
        self, async_session: AsyncSession, user_factory, user_repository
    ) -> None:
        """find_all_paginated returns paginated users."""
        # Arrange
        await user_factory(email="user1@example.com")
        await user_factory(email="user2@example.com")
        await user_factory(email="user3@example.com")

        # Act
        users = await user_repository.find_all_paginated(
            async_session, limit=2, offset=0
        )

        # Assert
        assert len(users) == 2

    @pytest.mark.asyncio
    async def test_find_all_paginated_offset(
        self, async_session: AsyncSession, user_factory, user_repository
    ) -> None:
        """find_all_paginated respects offset parameter."""
        # Arrange
        await user_factory(email="a@example.com")
        await user_factory(email="b@example.com")
        await user_factory(email="c@example.com")

        # Act
        users = await user_repository.find_all_paginated(
            async_session, limit=2, offset=1
        )

        # Assert
        assert len(users) == 2
        # Should skip first user alphabetically

    @pytest.mark.asyncio
    async def test_get_or_create_oauth_user_creates_new_user(
        self,
        async_session: AsyncSession,
        user_repository,
        mock_github_user_response,
        mock_github_token_response,
    ) -> None:
        """get_or_create_oauth_user creates new user when no existing OAuth account."""
        # Act
        user = await user_repository.get_or_create_oauth_user(
            async_session,
            mock_github_user_response,
            "github",
            mock_github_token_response,
        )

        # Assert
        assert user.id is not None
        assert user.email == mock_github_user_response["email"]
        assert user.is_verified is True
        assert user.is_active is True

    @pytest.mark.asyncio
    async def test_get_or_create_oauth_user_links_existing_user(
        self,
        async_session: AsyncSession,
        user_factory,
        user_repository,
        mock_github_user_response,
        mock_github_token_response,
    ) -> None:
        """get_or_create_oauth_user links to existing user with same email."""
        # Arrange
        existing_user = await user_factory(email=mock_github_user_response["email"])

        # Act
        user = await user_repository.get_or_create_oauth_user(
            async_session,
            mock_github_user_response,
            "github",
            mock_github_token_response,
        )

        # Assert
        assert user.id == existing_user.id
        # Verify OAuth account was created

        result = await async_session.execute(
            select(OAuthAccountEntity).where(OAuthAccountEntity.user_id == user.id)
        )
        oauth_account = result.scalars().first()
        assert oauth_account is not None
        assert oauth_account.provider == "github"

    @pytest.mark.asyncio
    async def test_get_or_create_oauth_user_rejects_unverified_email(
        self,
        async_session: AsyncSession,
        user_factory,
        user_repository,
        mock_github_user_response,
        mock_github_token_response,
    ) -> None:
        """An unverified provider email must not adopt an existing account.

        Regression guard for account takeover: anyone can put a victim's
        address on their own provider account, so an unconfirmed address is
        attacker-controlled text rather than an identity claim.
        """
        # Arrange: a local account already owns the address
        existing_user = await user_factory(email=mock_github_user_response["email"])
        unverified_info = {**mock_github_user_response, "email_verified": False}

        # Act / Assert
        with pytest.raises(ValueError, match="has not been confirmed"):
            await user_repository.get_or_create_oauth_user(
                async_session,
                unverified_info,
                "github",
                mock_github_token_response,
            )

        # The victim's account is untouched and no OAuth link was created
        result = await async_session.execute(
            select(OAuthAccountEntity).where(
                OAuthAccountEntity.user_id == existing_user.id
            )
        )
        assert result.scalars().first() is None

    @pytest.mark.asyncio
    async def test_get_or_create_oauth_user_unverified_email_creates_nothing(
        self,
        async_session: AsyncSession,
        user_repository,
        mock_github_user_response,
        mock_github_token_response,
    ) -> None:
        """An unverified provider email cannot bootstrap a brand-new account."""
        unverified_info = {**mock_github_user_response, "email_verified": False}

        with pytest.raises(ValueError, match="has not been confirmed"):
            await user_repository.get_or_create_oauth_user(
                async_session,
                unverified_info,
                "github",
                mock_github_token_response,
            )

        found = await user_repository.find_by_email(
            async_session, mock_github_user_response["email"]
        )
        assert found is None

    @pytest.mark.asyncio
    async def test_update_existing_oauth_user_ignores_unverified_email(
        self,
        async_session: AsyncSession,
        user_factory,
        oauth_account_factory,
        user_repository,
        mock_github_user_response,
        mock_github_token_response,
    ) -> None:
        """A linked account keeps its address when the provider one is unverified."""
        # Arrange
        user = await user_factory(email="original@example.com")
        await oauth_account_factory(
            user=user,
            provider="github",
            account_id=str(mock_github_user_response["id"]),
        )
        hijack_info = {
            **mock_github_user_response,
            "email": "victim@corp.com",
            "email_verified": False,
        }

        # Act
        updated = await user_repository.get_or_create_oauth_user(
            async_session, hijack_info, "github", mock_github_token_response
        )

        # Assert
        assert updated.email == "original@example.com"

    @staticmethod
    def _azure_common_info(email: str) -> dict:
        """Azure user info as normalized on 'common' without ``xms_edov``."""
        return {
            "id": "attacker-azure-oid",
            "email": email,
            "email_verified": True,
            "email_linkable": False,
            "name": "Attacker",
            "avatar_url": "",
            "username": "",
        }

    @pytest.mark.asyncio
    async def test_resolve_oauth_user_unlinkable_email_does_not_link_existing_user(
        self,
        async_session: AsyncSession,
        user_factory,
        user_repository,
        mock_azure_token_response,
    ) -> None:
        """nOAuth: an Entra mail the provider does not vouch for takes nothing over.

        Any tenant admin can give their own user a victim's ``mail``; the login
        is refused rather than linked, and no second account is created.
        """
        existing_user = await user_factory(email="admin@victim.com")

        with pytest.raises(ValueError, match="already exists"):
            await user_repository.resolve_oauth_user(
                async_session,
                self._azure_common_info("admin@victim.com"),
                "azure",
                mock_azure_token_response,
                require_approval=True,
            )

        links = await async_session.execute(
            select(OAuthAccountEntity).where(OAuthAccountEntity.provider == "azure")
        )
        assert links.scalars().first() is None
        users = await async_session.execute(
            select(UserEntity).where(UserEntity.email == "admin@victim.com")
        )
        assert [user.id for user in users.scalars().all()] == [existing_user.id]

    @pytest.mark.asyncio
    async def test_resolve_oauth_user_missing_linkable_flag_does_not_link(
        self,
        async_session: AsyncSession,
        user_factory,
        user_repository,
        mock_github_user_response,
        mock_github_token_response,
    ) -> None:
        """User info without ``email_linkable`` fails closed for linking."""
        await user_factory(email=mock_github_user_response["email"])
        info = {
            k: v for k, v in mock_github_user_response.items() if k != "email_linkable"
        }

        with pytest.raises(ValueError, match="already exists"):
            await user_repository.resolve_oauth_user(
                async_session, info, "github", mock_github_token_response
            )

    @pytest.mark.asyncio
    async def test_resolve_oauth_user_new_azure_user_on_common_gets_pending_account(
        self,
        async_session: AsyncSession,
        user_repository,
        mock_azure_token_response,
    ) -> None:
        """An unlinkable address matching no account still signs up for approval."""
        result = await user_repository.resolve_oauth_user(
            async_session,
            self._azure_common_info("new.user@example.com"),
            "azure",
            mock_azure_token_response,
            require_approval=True,
        )

        assert result.created is True
        assert result.user.email == "new.user@example.com"
        assert result.user.is_verified is False
        assert result.user.roles == []
        links = await async_session.execute(
            select(OAuthAccountEntity).where(
                OAuthAccountEntity.user_id == result.user.id
            )
        )
        assert links.scalars().one().provider == "azure"

    @pytest.mark.asyncio
    async def test_update_existing_oauth_user_ignores_unlinkable_email(
        self,
        async_session: AsyncSession,
        user_factory,
        oauth_account_factory,
        user_repository,
        mock_azure_token_response,
    ) -> None:
        """A linked account keeps its address when the new one is unlinkable."""
        user = await user_factory(email="original@example.com")
        await oauth_account_factory(
            user=user, provider="azure", account_id="attacker-azure-oid"
        )

        updated = await user_repository.get_or_create_oauth_user(
            async_session,
            self._azure_common_info("victim@corp.com"),
            "azure",
            mock_azure_token_response,
        )

        assert updated.id == user.id
        assert updated.email == "original@example.com"

    @pytest.mark.asyncio
    async def test_get_or_create_oauth_user_updates_existing_oauth_user(
        self,
        async_session: AsyncSession,
        user_factory,
        oauth_account_factory,
        user_repository,
        mock_github_user_response,
        mock_github_token_response,
    ) -> None:
        """get_or_create_oauth_user updates existing OAuth account."""
        # Arrange
        user = await user_factory(email=mock_github_user_response["email"])
        oauth_account = await oauth_account_factory(
            user=user,
            provider="github",
            account_id=str(mock_github_user_response["id"]),
            access_token="old_token",
        )

        # Act
        updated_user = await user_repository.get_or_create_oauth_user(
            async_session,
            mock_github_user_response,
            "github",
            mock_github_token_response,
        )

        # Assert
        assert updated_user.id == user.id
        # Verify token was updated
        await async_session.refresh(oauth_account)
        assert oauth_account.access_token == mock_github_token_response["access_token"]

    @pytest.mark.asyncio
    async def test_get_or_create_oauth_user_inactive_user_raises(
        self,
        async_session: AsyncSession,
        user_factory,
        oauth_account_factory,
        user_repository,
        mock_github_user_response,
        mock_github_token_response,
    ) -> None:
        """get_or_create_oauth_user raises for inactive user."""
        # Arrange
        user = await user_factory(
            email=mock_github_user_response["email"], is_active=False
        )
        await oauth_account_factory(
            user=user,
            provider="github",
            account_id=str(mock_github_user_response["id"]),
        )

        # Act & Assert
        with pytest.raises(ValueError, match="account has been deactivated"):
            await user_repository.get_or_create_oauth_user(
                async_session,
                mock_github_user_response,
                "github",
                mock_github_token_response,
            )

    @pytest.mark.asyncio
    async def test_get_or_create_oauth_user_pending_user_is_not_auto_verified(
        self,
        async_session: AsyncSession,
        user_factory,
        oauth_account_factory,
        user_repository,
        mock_github_user_response,
        mock_github_token_response,
    ) -> None:
        """Signing in again must not approve a pending user."""
        user = await user_factory(
            email=mock_github_user_response["email"], is_verified=False
        )
        await oauth_account_factory(
            user=user,
            provider="github",
            account_id=str(mock_github_user_response["id"]),
        )

        result = await user_repository.resolve_oauth_user(
            async_session,
            mock_github_user_response,
            "github",
            mock_github_token_response,
            require_approval=True,
        )

        assert result.user.id == user.id
        assert result.created is False
        assert result.user.is_verified is False

    @pytest.mark.asyncio
    async def test_get_or_create_oauth_user_email_link_keeps_pending(
        self,
        async_session: AsyncSession,
        user_factory,
        user_repository,
        mock_github_user_response,
        mock_github_token_response,
    ) -> None:
        """Linking a provider to an unverified account by email keeps it pending."""
        user = await user_factory(
            email=mock_github_user_response["email"], is_verified=False
        )

        result = await user_repository.resolve_oauth_user(
            async_session,
            mock_github_user_response,
            "github",
            mock_github_token_response,
        )

        assert result.user.id == user.id
        assert result.created is False
        assert result.user.is_verified is False

    @pytest.mark.asyncio
    async def test_resolve_oauth_user_new_user_pending_when_approval_required(
        self,
        async_session: AsyncSession,
        user_repository,
        mock_github_user_response,
        mock_github_token_response,
    ) -> None:
        """A first OAuth login creates an unverified user without roles."""
        result = await user_repository.resolve_oauth_user(
            async_session,
            mock_github_user_response,
            "github",
            mock_github_token_response,
            require_approval=True,
        )

        assert result.created is True
        assert result.user.is_verified is False
        assert result.user.is_active is True
        assert result.user.roles == []

    @pytest.mark.asyncio
    async def test_resolve_oauth_user_new_user_verified_without_approval(
        self,
        async_session: AsyncSession,
        user_repository,
        mock_github_user_response,
        mock_github_token_response,
    ) -> None:
        """With the gate off, a new OAuth user gets access right away."""
        result = await user_repository.resolve_oauth_user(
            async_session,
            mock_github_user_response,
            "github",
            mock_github_token_response,
            require_approval=False,
        )

        assert result.created is True
        assert result.user.is_verified is True
        assert result.user.roles == [DefaultUserRoles.USER]

    @pytest.mark.asyncio
    async def test_approve_verifies_and_assigns_default_role(
        self, async_session: AsyncSession, user_factory, user_repository
    ) -> None:
        user = await user_factory(is_verified=False, roles=[])

        approved = await user_repository.approve(async_session, user.id)

        assert approved is not None
        assert approved.is_verified is True
        assert approved.roles == [DefaultUserRoles.USER]

    @pytest.mark.asyncio
    async def test_approve_keeps_existing_roles(
        self, async_session: AsyncSession, user_factory, user_repository
    ) -> None:
        user = await user_factory(is_verified=False, roles=["custom"])

        approved = await user_repository.approve(async_session, user.id)

        assert approved is not None
        assert approved.roles == ["custom"]

    @pytest.mark.asyncio
    async def test_approve_unknown_user(
        self, async_session: AsyncSession, user_repository
    ) -> None:
        assert await user_repository.approve(async_session, 999_999) is None

    @pytest.mark.asyncio
    async def test_find_active_admins(
        self, async_session: AsyncSession, user_factory, user_repository
    ) -> None:
        await user_factory(email="b-admin@example.com", is_admin=True)
        await user_factory(email="a-admin@example.com", is_admin=True)
        await user_factory(email="off@example.com", is_admin=True, is_active=False)
        await user_factory(email="user@example.com", is_admin=False)

        admins = await user_repository.find_active_admins(async_session)

        assert [a.email for a in admins] == [
            "a-admin@example.com",
            "b-admin@example.com",
        ]

    @pytest.mark.asyncio
    async def test_get_or_create_oauth_user_normalizes_scope(
        self, async_session: AsyncSession, user_repository, mock_github_user_response
    ) -> None:
        """get_or_create_oauth_user normalizes scope from list to string."""
        # Arrange
        token_with_list_scope = {
            "access_token": "token123",
            "token_type": "Bearer",
            "scope": ["read:user", "user:email"],
            "expires_in": 3600,
        }

        # Act
        user = await user_repository.get_or_create_oauth_user(
            async_session, mock_github_user_response, "github", token_with_list_scope
        )

        # Assert
        result = await async_session.execute(
            select(OAuthAccountEntity).where(OAuthAccountEntity.user_id == user.id)
        )
        oauth_account = result.scalars().first()
        assert oauth_account.scope == "read:user user:email"

    @pytest.mark.asyncio
    async def test_get_or_create_oauth_user_handles_expires_in(
        self, async_session: AsyncSession, user_repository, mock_github_user_response
    ) -> None:
        """get_or_create_oauth_user sets expiration from expires_in."""
        # Arrange
        token_with_expiry = {
            "access_token": "token123",
            "token_type": "Bearer",
            "expires_in": 7200,  # 2 hours
        }

        # Act
        user = await user_repository.get_or_create_oauth_user(
            async_session, mock_github_user_response, "github", token_with_expiry
        )

        # Assert

        result = await async_session.execute(
            select(OAuthAccountEntity).where(OAuthAccountEntity.user_id == user.id)
        )
        oauth_account = result.scalars().first()
        assert oauth_account.expires_at is not None
        # Expiration should be roughly 2 hours from now
        # Handle both naive and aware datetimes (SQLite may return naive)
        now = datetime.now(UTC)
        expires_at = oauth_account.expires_at
        if expires_at.tzinfo:
            expires_ts = expires_at.timestamp()
        else:
            expires_ts = expires_at.replace(tzinfo=UTC).timestamp()
        now_ts = now.timestamp()
        time_diff = expires_ts - now_ts
        # Allow wider range due to base time truncation in get_expiration_time
        assert 7000 <= time_diff <= 7300
