"""Write a new Fernet key for the encrypted database columns to an env file.

Only for the local secret provider. An existing key is never replaced, because
data encrypted with it could not be read anymore.
"""

import logging
from pathlib import Path

from cryptography.fernet import Fernet
from dotenv import dotenv_values, set_key

logger = logging.getLogger(__name__)

KEY_NAME = "mn-db-encryption-key"
# Every spelling under which appkit-commons finds the secret.
KEY_ALIASES = (
    KEY_NAME,
    KEY_NAME.upper(),
    KEY_NAME.replace("-", "_").upper(),
    KEY_NAME.replace("-", "_"),
)


def _is_set(value: str | None) -> bool:
    """Empty values and `<...>` placeholders from an env template do not count."""
    return bool(value) and not value.startswith("<")


def init_db_key(env_file: Path) -> bool:
    """Add a key to `env_file` unless it has one. Returns True if it wrote one."""
    values = dotenv_values(env_file)
    if any(_is_set(values.get(name)) for name in KEY_ALIASES):
        logger.info("%s is already set in %s, left unchanged", KEY_NAME, env_file)
        return False

    set_key(
        env_file,
        KEY_NAME,
        Fernet.generate_key().decode(),
        quote_mode="never",
        follow_symlinks=True,
    )
    logger.info("Wrote a new %s to %s. Back it up.", KEY_NAME, env_file)
    return True
