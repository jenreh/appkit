"""Add the CopilotKit conversation store tables.

``copilotkit_conversation_entries`` holds one chat message per row, linked to
the message before it; ``copilotkit_conversations`` points at the newest entry
of each thread. Message contents, titles, metadata and pending tool requests
are Fernet-encrypted text (``EncryptedString``).

Revision ID: 2b44e0ad3d0f
Revises: be2a7266fe6a
Create Date: 2026-12-09 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "2b44e0ad3d0f"  # pragma: allowlist secret
down_revision: str | None = "be2a7266fe6a"  # pragma: allowlist secret
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "copilotkit_conversation_entries",
        sa.Column("id", sa.String(length=64), nullable=False),
        sa.Column("parent_id", sa.String(length=64), nullable=True),
        sa.Column("kind", sa.String(length=32), nullable=False),
        sa.Column("message", sa.String(), nullable=False),
        sa.Column(
            "created",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["parent_id"], ["copilotkit_conversation_entries.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_copilotkit_conversation_entries_parent_id",
        "copilotkit_conversation_entries",
        ["parent_id"],
        unique=False,
    )
    op.create_table(
        "copilotkit_conversations",
        sa.Column("conversation_id", sa.String(length=255), nullable=False),
        sa.Column("head_id", sa.String(length=64), nullable=True),
        sa.Column("scope", sa.String(length=255), nullable=True),
        sa.Column("revision", sa.String(length=64), nullable=False),
        sa.Column("usage", sa.JSON(), nullable=False),
        sa.Column("deferred_tool_requests", sa.String(), nullable=True),
        sa.Column("forked_from", sa.String(length=255), nullable=True),
        sa.Column("forked_at", sa.String(length=64), nullable=True),
        sa.Column("title", sa.String(), nullable=True),
        sa.Column("metadata", sa.String(), nullable=True),
        sa.Column("branches", sa.JSON(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("format_version", sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(["head_id"], ["copilotkit_conversation_entries.id"]),
        sa.PrimaryKeyConstraint("conversation_id"),
    )
    op.create_index(
        "ix_copilotkit_conversations_scope_updated",
        "copilotkit_conversations",
        ["scope", "updated_at"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_copilotkit_conversations_scope_updated",
        table_name="copilotkit_conversations",
    )
    op.drop_table("copilotkit_conversations")
    op.drop_index(
        "ix_copilotkit_conversation_entries_parent_id",
        table_name="copilotkit_conversation_entries",
    )
    op.drop_table("copilotkit_conversation_entries")
