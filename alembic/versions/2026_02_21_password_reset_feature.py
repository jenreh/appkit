"""password_reset_feature

Does nothing any more: appkit-auth creates and upgrades these tables itself. The
revision stays because databases may have it as their current one.

Revision ID: cad2e9f4g5h6
Revises: d2e3f4g5h6i7
Create Date: 2026-02-21 15:30:00.000000

"""

from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = "cad2e9f4g5h6"
down_revision: str | None = "d2e3f4g5h6i7"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
