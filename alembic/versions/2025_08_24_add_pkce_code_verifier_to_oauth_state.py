"""add_pkce_code_verifier_to_oauth_state

Does nothing any more: appkit-auth creates and upgrades this column itself. The
revision stays because databases may have it as their current one.

Revision ID: 9a8b7c6d5e4f
Revises: 4149573f35c1
Create Date: 2025-08-24 00:00:00.000000

"""

from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = "9a8b7c6d5e4f"
down_revision: str | None = "4149573f35c1"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
