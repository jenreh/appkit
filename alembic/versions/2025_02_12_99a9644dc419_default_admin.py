"""Add a default administrator.

Does nothing any more: `task admin:bootstrap` creates the first administrator from
secrets. The revision stays because later ones build on it.

Revision ID: 99a9644dc419
Revises: e28d60677b52
Create Date: 2025-02-12 15:46:33.407885

"""

from collections.abc import Sequence

# revision identifiers, used by Alembic.
revision: str = "99a9644dc419"
down_revision: str | None = "e28d60677b52"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
