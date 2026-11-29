"""Create the first administrator from secrets.

appkit-user ships no default credentials. `appkit-user bootstrap-admin` runs this
safely any number of times: it does nothing while an active administrator exists.
The password has to be changed at first login.
"""

import logging

from sqlalchemy import select

from appkit_commons.configuration.secret_provider import (
    SecretNotFoundError,
    get_secret,
)
from appkit_commons.database.session import get_asyncdb_session
from appkit_user.authentication.backend.database.entities import UserEntity
from appkit_user.authentication.password_policy import (
    MIN_PASSWORD_LENGTH,
    PASSWORD_REGEX,
)

logger = logging.getLogger(__name__)

# Names of the secret store entries, not secret values. CodeQL takes any value
# named like a secret or password for one and flags the secret backends,
# which log the entry name they read.
_EMAIL_ENTRY = "mn-admin-email"
_INITIAL_LOGIN_ENTRY = "mn-admin-password"  # noqa: S105


class BootstrapError(ValueError):
    """The administrator secrets are unusable."""


def build_admin(email: str, password: str) -> UserEntity:
    """Validate the secrets and build the administrator entity.

    Raises:
        BootstrapError: If the email address or the password is not acceptable.
    """
    if "@" not in email:
        raise BootstrapError(f"{_EMAIL_ENTRY} must be an email address")
    if not PASSWORD_REGEX.match(password):
        raise BootstrapError(
            f"{_INITIAL_LOGIN_ENTRY} must have at least {MIN_PASSWORD_LENGTH} "
            "characters with upper case, lower case, a digit and a special character"
        )
    admin = UserEntity(
        email=email,
        name="Administrator",
        is_active=True,
        is_admin=True,
        is_verified=True,
        needs_password_reset=True,
        roles=[],
    )
    admin.password = password
    return admin


async def bootstrap_admin() -> bool:
    """Create the administrator if there is none. Returns whether one was created.

    Needs a registered `DatabaseConfig` and the `auth_users` table.

    Raises:
        BootstrapError: If the email address or the password is not acceptable.
    """
    async with get_asyncdb_session() as session:
        result = await session.execute(
            select(UserEntity.id).where(UserEntity.is_admin, UserEntity.is_active)
        )
        if result.first() is not None:
            logger.info("An active administrator exists, nothing to do")
            return False

        try:
            email = get_secret(_EMAIL_ENTRY)
            password = get_secret(_INITIAL_LOGIN_ENTRY)
        except SecretNotFoundError:
            logger.warning(
                "No active administrator exists. Set the %s and %s secrets "
                "and run this command again",
                _EMAIL_ENTRY,
                _INITIAL_LOGIN_ENTRY,
            )
            return False

        session.add(build_admin(email, password))
        logger.info("Created the first administrator")
        return True
