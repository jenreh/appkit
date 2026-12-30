"""Add the login throttle table.

Does nothing any more: appkit-auth creates and upgrades this table itself. The
revision stays because databases may have it as their current one.

Revision ID: 3437afddcf55
Revises: b3c4d5e6f7a8
Create Date: 2026-11-02 14:00:00.000000
"""

from collections.abc import Sequence

revision: str = "3437afddcf55"  # pragma: allowlist secret
down_revision: str | None = "b3c4d5e6f7a8"  # pragma: allowlist secret
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
