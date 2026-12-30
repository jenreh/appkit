"""Force a password reset for the seeded admin account.

Revision 9beec6124919 used to seed ``admin@aila-solutions.com`` with a fixed
password hash. Installs that still carry that exact hash get ``needs_password_reset``
set, so the next password login must choose a new password before a session
is created. Accounts whose password was already changed are left untouched.

Downgrade is a no-op: clearing the flag would re-arm the published credential.

Revision ID: e903b1fd3b99
Revises: 3437afddcf55
Create Date: 2026-11-21 06:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "e903b1fd3b99"  # pragma: allowlist secret
down_revision: str | None = "3437afddcf55"  # pragma: allowlist secret
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_SEEDED_EMAIL = "admin@aila-solutions.com"
_SEEDED_HASH = (
    "scrypt:32768:8:1$bIA8HVQhPyudwZyV$76d044d2322d395a3a9c95b29337c0c4d24e2426d86d"
    "246cc72095fe2455be0540590ecea3c4d433262ea9d9aaa44eaa285363eed568451895ef2565"
    "2911a2dc"
)


def upgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE public.auth_users SET needs_password_reset = true "
            "WHERE email = :email AND _password = :seeded_hash"
        ).bindparams(email=_SEEDED_EMAIL, seeded_hash=_SEEDED_HASH)
    )


def downgrade() -> None:
    pass
