"""Let admins choose the models each skill is available on.

``model_ids`` stays NULL for existing rows, which keeps them available on every
model of their account.

Revision ID: 9d3f6b2c8a41
Revises: 7c1e9a4b5d20
Create Date: 2026-12-12 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from appkit_commons.database.entities import ArrayType

from alembic import op

revision: str = "9d3f6b2c8a41"  # pragma: allowlist secret
down_revision: str | None = "7c1e9a4b5d20"  # pragma: allowlist secret
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "assistant_skills",
        sa.Column("model_ids", ArrayType(sa.String), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("assistant_skills", "model_ids")
