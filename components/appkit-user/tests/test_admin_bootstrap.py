"""Tests for the first-administrator bootstrap."""

import contextlib
import logging
from collections.abc import AsyncIterator
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from appkit_commons.testing import TEST_PASSWORD
from appkit_user.authentication.backend.database import UserEntity
from appkit_user.authentication.backend.services import admin_bootstrap
from appkit_user.authentication.backend.services.admin_bootstrap import (
    BootstrapError,
    bootstrap_admin,
)

EMAIL = "root@example.com"


@pytest.fixture(autouse=True)
def database(monkeypatch: pytest.MonkeyPatch, async_session: AsyncSession) -> None:
    @contextlib.asynccontextmanager
    async def session() -> AsyncIterator[AsyncSession]:
        yield async_session
        await async_session.flush()

    monkeypatch.setattr(admin_bootstrap, "get_asyncdb_session", session)


@pytest.fixture
def secrets(monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    values = {"mn-admin-email": EMAIL, "mn-admin-password": TEST_PASSWORD}

    def get_secret(name: str) -> str:
        if name not in values:
            raise admin_bootstrap.SecretNotFoundError(name)
        return values[name]

    monkeypatch.setattr(admin_bootstrap, "get_secret", get_secret)
    return values


async def _users(session: AsyncSession) -> list[UserEntity]:
    return list((await session.execute(select(UserEntity))).scalars())


async def test_creates_an_admin_who_must_change_the_password(
    async_session: AsyncSession, secrets: dict[str, str]
) -> None:
    assert await bootstrap_admin() is True

    (admin,) = await _users(async_session)
    assert admin.email == EMAIL
    assert admin.is_admin
    assert admin.is_active
    assert admin.is_verified
    assert admin.needs_password_reset
    assert admin.check_password(TEST_PASSWORD)


async def test_does_nothing_while_an_active_admin_exists(
    async_session: AsyncSession, secrets: dict[str, str], user_factory: Any
) -> None:
    await user_factory(is_admin=True, is_active=True)

    assert await bootstrap_admin() is False

    assert len(await _users(async_session)) == 1


async def test_a_deactivated_admin_does_not_count(
    async_session: AsyncSession, secrets: dict[str, str], user_factory: Any
) -> None:
    await user_factory(is_admin=True, is_active=False)

    assert await bootstrap_admin() is True


@pytest.mark.parametrize("missing", ["mn-admin-email", "mn-admin-password"])
async def test_warns_when_a_secret_is_missing(
    async_session: AsyncSession,
    secrets: dict[str, str],
    caplog: pytest.LogCaptureFixture,
    missing: str,
) -> None:
    del secrets[missing]
    caplog.set_level(logging.WARNING)

    assert await bootstrap_admin() is False

    assert await _users(async_session) == []
    assert "No active administrator" in caplog.text


@pytest.mark.parametrize(
    ("name", "value"),
    [("mn-admin-email", "admin"), ("mn-admin-password", "too-weak")],
)
async def test_rejects_invalid_secrets_without_leaking_them(
    async_session: AsyncSession, secrets: dict[str, str], name: str, value: str
) -> None:
    secrets[name] = value

    with pytest.raises(BootstrapError) as error:
        await bootstrap_admin()

    assert name in str(error.value)
    assert "too-weak" not in str(error.value)
    assert await _users(async_session) == []
