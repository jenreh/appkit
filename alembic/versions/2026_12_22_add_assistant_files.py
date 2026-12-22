"""Add the provider-neutral files of the assistant.

``assistant_files`` holds what is known about a file and its text,
``assistant_file_blobs`` its encrypted content and ``assistant_file_chunks``
the passages to search. Needs the ``vector`` extension (pgvector).

Revision ID: 4f8a1c7e2d95
Revises: 9d3f6b2c8a41
Create Date: 2026-12-22 01:30:00.000000
"""

from collections.abc import Sequence
from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql
from sqlalchemy.types import UserDefinedType

from alembic import op

revision: str = "4f8a1c7e2d95"  # pragma: allowlist secret
down_revision: str | None = "9d3f6b2c8a41"  # pragma: allowlist secret
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


class _Vector(UserDefinedType[Any]):
    """Without a length, so another embedding model needs no migration."""

    def get_col_spec(self, **_: Any) -> str:
        return "vector"


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "assistant_files",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("thread_id", sa.String(length=255), nullable=False),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("media_type", sa.String(length=100), nullable=False),
        sa.Column("size", sa.Integer(), nullable=False),
        sa.Column("page_count", sa.Integer(), nullable=False),
        sa.Column("char_count", sa.Integer(), nullable=False),
        sa.Column("pages", sa.String(), nullable=False),
        sa.Column("embedding_model", sa.String(length=200), nullable=True),
        sa.Column("sent", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_assistant_files_owner", "assistant_files", ["user_id", "thread_id"]
    )
    op.create_index("ix_assistant_files_expires_at", "assistant_files", ["expires_at"])
    op.create_table(
        "assistant_file_blobs",
        sa.Column(
            "file_id",
            sa.Uuid(),
            sa.ForeignKey("assistant_files.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("data", sa.LargeBinary(), nullable=False),
    )
    op.create_table(
        "assistant_file_chunks",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column(
            "file_id",
            sa.Uuid(),
            sa.ForeignKey("assistant_files.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("page", sa.Integer(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("text", sa.String(), nullable=False),
        sa.Column("tsv", postgresql.TSVECTOR(), nullable=True),
        sa.Column("embedding", _Vector(), nullable=True),
    )
    op.create_index(
        "ix_assistant_file_chunks_file_id", "assistant_file_chunks", ["file_id"]
    )


def downgrade() -> None:
    # The extension stays: other tables may use it.
    op.drop_table("assistant_file_chunks")
    op.drop_table("assistant_file_blobs")
    op.drop_table("assistant_files")
