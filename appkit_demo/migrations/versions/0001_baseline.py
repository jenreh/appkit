"""All tables of the app, with the models and the prompt it starts with.

It replaces the revisions in the folder `alembic`, which also created tables of the
login, the scheduler and of features that no longer exist.

Revision ID: 0001
Revises:
Create Date: 2026-12-31
"""

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import sqlalchemy as sa
from sqlalchemy_utils import StringEncryptedType
from sqlalchemy_utils.types.encrypted.encrypted_type import FernetEngine

from appkit_commons.database.entities import get_cipher_key

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_BASELINE = Path(__file__).parents[1] / "baseline"

# Not EncryptedString, which makes another key from the same setting.
_KEY = StringEncryptedType(sa.Unicode(), get_cipher_key, FernetEngine)

_TABLES = [
    "imagecreator_generator_models",
    "imagecreator_generated_images",
    "copilotkit_conversations",
    "copilotkit_conversation_entries",
    "assistant_user_skill_selections",
    "assistant_user_prompts",
    "assistant_file_uploads",
    "assistant_thread",
    "assistant_system_prompt",
    "assistant_skills",
    "assistant_mcp_user_token",
    "assistant_mcp_servers",
    "assistant_file_chunks",
    "assistant_file_blobs",
    "assistant_files",
    "assistant_ai_models",
]


def upgrade() -> None:
    connection = op.get_bind()
    for statement in _read("schema.sql").split(";\n"):
        if statement.strip():
            connection.exec_driver_sql(statement)

    op.bulk_insert(_table("assistant_ai_models"), json.loads(_read("models.json")))
    # An administrator replaces the key in the app.
    generators = [
        generator | {"api_key": "PLACEHOLDER"}
        for generator in json.loads(_read("image_generators.json"))
    ]
    op.bulk_insert(
        _table(
            "imagecreator_generator_models",
            sa.column("api_key", _KEY),
            sa.column("extra_config", sa.JSON()),
        ),
        generators,
    )
    prompt: dict[str, Any] = {
        "name": "Version 1",
        # The old history wrote the text without a line break at the end.
        "prompt": _read("system_prompt.md").rstrip("\n"),
        "version": 1,
        "user_id": 1,
        "created_at": sa.func.now(),
    }
    op.execute(sa.insert(_table("assistant_system_prompt")).values(prompt))


def downgrade() -> None:
    for table in _TABLES:
        op.drop_table(table)


def _read(name: str) -> str:
    return (_BASELINE / name).read_text(encoding="utf-8")


def _table(name: str, *columns: sa.ColumnClause[Any]) -> sa.TableClause:
    """The table as it is now, so that later changes of the models don't matter."""
    known = {column.name for column in columns}
    others = [
        sa.column(column["name"], column["type"])
        for column in sa.inspect(op.get_bind()).get_columns(name)
        if column["name"] not in known
    ]
    return sa.table(name, *columns, *others)
