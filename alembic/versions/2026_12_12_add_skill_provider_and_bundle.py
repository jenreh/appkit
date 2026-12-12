"""Make assistant skills provider-neutral.

Adds ``provider`` (existing rows become ``openai``), the stored zip
``bundle`` and its ``bundle_sha256`` to ``assistant_skills``. Gemini skills
keep their zip in the database because Gemini has no remote skill store.

Revision ID: 7c1e9a4b5d20
Revises: 2b44e0ad3d0f
Create Date: 2026-12-12 09:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "7c1e9a4b5d20"  # pragma: allowlist secret
down_revision: str | None = "2b44e0ad3d0f"  # pragma: allowlist secret
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "assistant_skills",
        sa.Column(
            "provider",
            sa.String(length=20),
            nullable=False,
            server_default="openai",
        ),
    )
    op.add_column(
        "assistant_skills",
        sa.Column("bundle", sa.LargeBinary(), nullable=True),
    )
    op.add_column(
        "assistant_skills",
        sa.Column("bundle_sha256", sa.String(length=64), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("assistant_skills", "bundle_sha256")
    op.drop_column("assistant_skills", "bundle")
    op.drop_column("assistant_skills", "provider")
