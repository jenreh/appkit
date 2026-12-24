"""Match the columns of the assistant and the image creator to their models.

Columns the models always fill become NOT NULL. Rows without a value get the
current time, or an empty list of messages. Two descriptions get the length some
databases already have; a downgrade keeps it, as shortening could lose text.

Revision ID: 3e7b9c1d5f28
Revises: 7c2e5b9a4d16
Create Date: 2026-12-24 08:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from appkit_commons.database.entities import EncryptedString

from alembic import op

revision: str = "3e7b9c1d5f28"  # pragma: allowlist secret
down_revision: str | None = "7c2e5b9a4d16"  # pragma: allowlist secret
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TIMESTAMPS = [
    ("assistant_ai_models", "created_at"),
    ("assistant_file_uploads", "created_at"),
    ("assistant_file_uploads", "updated_at"),
    ("assistant_mcp_user_token", "created_at"),
    ("assistant_mcp_user_token", "updated_at"),
    ("assistant_skills", "last_synced"),
    ("assistant_thread", "created_at"),
    ("assistant_thread", "updated_at"),
    ("imagecreator_generator_models", "created_at"),
]


def _fill(table: str, column: sa.ColumnClause, value: object) -> None:
    target = sa.table(table, column)
    op.execute(sa.update(target).where(column.is_(None)).values({column.name: value}))


def upgrade() -> None:
    for table, name in _TIMESTAMPS:
        _fill(table, sa.column(name, sa.DateTime(timezone=True)), sa.func.now())
        op.alter_column(table, name, nullable=False)

    op.alter_column("assistant_skills", "description", type_=sa.String(5000))
    op.alter_column("assistant_user_prompts", "description", type_=sa.String(2000))

    # The messages are encrypted JSON.
    _fill("assistant_thread", sa.column("messages", EncryptedString()), "[]")
    op.alter_column("assistant_thread", "messages", nullable=False)


def downgrade() -> None:
    op.alter_column("assistant_thread", "messages", nullable=True)
    for table, name in reversed(_TIMESTAMPS):
        op.alter_column(table, name, nullable=True)
