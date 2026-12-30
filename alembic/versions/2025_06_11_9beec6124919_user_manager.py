"""user_manager

Revision ID: 9beec6124919
Revises: 5beb0946474a
Create Date: 2025-06-11 23:30:43.380276

"""

from collections.abc import Sequence

import sqlalchemy as sa

from appkit_auth.database import create_user_tables, drop_user_tables

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "9beec6124919"
down_revision: str | None = "8bcdef012345"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.drop_table("oauth_access_token")
    op.drop_table("oauth_account")
    op.drop_table("oauth_user")
    op.drop_table("referenceteammemberlink")
    op.drop_table("referencetechnologylink")
    op.drop_table("referencetaglink")
    op.drop_table("language")
    op.drop_table("education")
    op.drop_table("workexperience")
    op.drop_table("projectreference")
    op.drop_table("profile")
    op.drop_table("technology")
    op.drop_table("tag")

    # Drop enums
    sa.Enum(name="proficiency").drop(op.get_bind(), checkfirst=True)
    sa.Enum(name="ciuenum").drop(op.get_bind(), checkfirst=True)

    # appkit-auth defines and upgrades its tables. They are created here because
    # later revisions refer to auth_users.
    create_user_tables(op.get_bind())


def downgrade() -> None:
    drop_user_tables(op.get_bind())
