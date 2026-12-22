"""`appkit-copilotkit-assistant`: maintenance of the assistant's data.

Run it from the project folder, next to `.env` and `configuration/`.
"""

import argparse
import asyncio
import logging
from collections.abc import Sequence
from pathlib import Path
from typing import Final

from dotenv import load_dotenv

logger = logging.getLogger(__name__)

ENV_FILE: Final = Path(".env")
CONFIG_FILE: Final = Path("configuration") / "config.yaml"


def _configure() -> bool:
    """Register the settings of the project; ``False`` outside a project."""
    if not CONFIG_FILE.is_file():
        logger.error("%s not found. Run this in the project folder.", CONFIG_FILE)
        return False
    # Before appkit-commons is imported: it reads SECRET_PROVIDER at import time.
    load_dotenv(ENV_FILE)

    from appkit_commons.configuration.configuration import (  # noqa: PLC0415
        ApplicationConfig,
    )
    from appkit_commons.registry import service_registry  # noqa: PLC0415
    from appkit_copilotkit.configuration import CopilotKitConfig  # noqa: PLC0415
    from appkit_copilotkit_assistant.configuration import (  # noqa: PLC0415
        CopilotKitAssistantConfig,
    )

    class ProjectConfig(ApplicationConfig):
        copilotkit: CopilotKitConfig = CopilotKitConfig()
        copilotkit_assistant: CopilotKitAssistantConfig = CopilotKitAssistantConfig()

    service_registry().configure(ProjectConfig, env_file=str(ENV_FILE))
    return True


def _reindex_files(_args: argparse.Namespace) -> int:
    # The entities need the registered configuration.
    from appkit_copilotkit_assistant.configuration import files_config  # noqa: PLC0415
    from appkit_copilotkit_assistant.setup import file_index  # noqa: PLC0415

    changed = asyncio.run(file_index(files_config()).reindex())
    logger.info("Reindexed %d files", changed)
    return 0


def _migrate_threads(args: argparse.Namespace) -> int:
    from appkit_copilotkit.configuration import copilotkit_config  # noqa: PLC0415
    from appkit_copilotkit_assistant.chat.old_threads import (  # noqa: PLC0415
        ThreadMigration,
    )
    from appkit_copilotkit_assistant.setup import thread_store  # noqa: PLC0415

    if copilotkit_config().conversation_store != "database":
        logger.error("Set app.copilotkit.conversation_store to database first.")
        return 1
    report = asyncio.run(ThreadMigration(thread_store()).run(dry_run=args.dry_run))
    logger.info(
        "%s: %d threads, moved before: %d, without text: %d, failed: %d",
        "Would move" if args.dry_run else "Moved",
        report.moved,
        report.present,
        report.empty,
        report.failed,
    )
    return 1 if report.failed else 0


def _delete_openai_files(args: argparse.Namespace) -> int:
    from appkit_copilotkit_assistant.chat.providers.old_uploads import (  # noqa: PLC0415
        delete_old_uploads,
    )

    report = asyncio.run(delete_old_uploads(dry_run=args.dry_run))
    logger.info(
        "%s: %d files, failed: %d",
        "Would delete" if args.dry_run else "Deleted",
        report.deleted,
        report.failed,
    )
    return 1 if report.failed else 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="appkit-copilotkit-assistant",
        description="Maintain the data of the assistant.",
    )
    commands = parser.add_subparsers(required=True, metavar="command")
    reindex = commands.add_parser(
        "reindex-files",
        help="embed all files again after the embedding model was changed",
    )
    reindex.set_defaults(run=_reindex_files)
    migrate = commands.add_parser(
        "migrate-threads",
        help="copy the threads of appkit-assistant 1.x into the new chat",
    )
    migrate.set_defaults(run=_migrate_threads)
    uploads = commands.add_parser(
        "delete-openai-files",
        help="delete the files that appkit-assistant 1.x uploaded to OpenAI",
    )
    uploads.set_defaults(run=_delete_openai_files)
    for command in (migrate, uploads):
        command.add_argument(
            "--dry-run", action="store_true", help="only count, change nothing"
        )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    args = _parser().parse_args(argv)
    return args.run(args) if _configure() else 1
