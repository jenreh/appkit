"""`appkit-user`: one-off setup commands for an app that uses appkit-user.

Run them from the project folder, next to `.env` and `configuration/`.
"""

import argparse
import asyncio
import logging
from collections.abc import Sequence
from pathlib import Path

from dotenv import load_dotenv

logger = logging.getLogger(__name__)

ENV_FILE = Path(".env")
CONFIG_FILE = Path("configuration") / "config.yaml"


def _init_db_key(args: argparse.Namespace) -> int:
    from appkit_user.cli.db_key import init_db_key  # noqa: PLC0415

    init_db_key(args.env_file)
    return 0


def _configure_app() -> bool:
    """Register the project's database settings. False outside a project folder."""
    if not CONFIG_FILE.is_file():
        logger.error("%s not found. Run this in the project folder.", CONFIG_FILE)
        return False
    # Before appkit-commons is imported: it reads SECRET_PROVIDER at import time.
    load_dotenv(ENV_FILE)

    from appkit_commons.configuration.configuration import (  # noqa: PLC0415
        ApplicationConfig,
    )
    from appkit_commons.registry import service_registry  # noqa: PLC0415

    # The base class is enough: only the database section is needed, and the
    # app's own sections are ignored.
    service_registry().configure(ApplicationConfig, env_file=str(ENV_FILE))
    return True


def _init_db(_args: argparse.Namespace) -> int:
    if not _configure_app():
        return 1

    # The entities need the registered configuration.
    from appkit_user.authentication.backend.database.schema import (  # noqa: PLC0415
        init_user_database,
    )

    asyncio.run(init_user_database())
    return 0


def _bootstrap_admin(_args: argparse.Namespace) -> int:
    if not _configure_app():
        return 1

    # The entities need the registered configuration.
    from appkit_user.authentication.backend.services.admin_bootstrap import (  # noqa: PLC0415
        BootstrapError,
        bootstrap_admin,
    )

    try:
        asyncio.run(bootstrap_admin())
    except BootstrapError as e:
        logger.error("Cannot create the administrator: %s", e)
        return 1
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="appkit-user",
        description="Setup commands for an app that uses appkit-user.",
    )
    commands = parser.add_subparsers(required=True, metavar="command")

    key = commands.add_parser(
        "init-db-key",
        help="write a new database encryption key to .env, keeping an existing one",
    )
    key.add_argument("--env-file", type=Path, default=ENV_FILE, help="default: ./.env")
    key.set_defaults(run=_init_db_key)

    tables = commands.add_parser(
        "init-db",
        help="create the missing database tables, keeping existing ones",
    )
    tables.set_defaults(run=_init_db)

    admin = commands.add_parser(
        "bootstrap-admin",
        help="create the first administrator from mn-admin-email and mn-admin-password",
    )
    admin.set_defaults(run=_bootstrap_admin)
    return parser


def main(argv: Sequence[str] | None = None) -> None:
    args = _parser().parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    raise SystemExit(args.run(args))
