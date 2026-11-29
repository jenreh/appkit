"""Hash auth session ids in place.

From appkit-user >= this release ``auth_sessions.session_id`` stores the SHA-256
hex digest of the browser's auth token instead of the token itself, so a leaked
row cannot be replayed. Existing rows are hashed with the same algorithm
(SHA-256 over the UTF-8 bytes, lowercase hex) so live sessions keep working.
The 64-char digest fits the ``VARCHAR(200)`` column.

Revision ID: be2a7266fe6a
Revises: e903b1fd3b99
Create Date: 2026-11-21 12:00:00.000000
"""

from collections.abc import Sequence

from alembic import op

revision: str = "be2a7266fe6a"  # pragma: allowlist secret
down_revision: str | None = "e903b1fd3b99"  # pragma: allowlist secret
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute(
        "UPDATE auth_sessions "
        "SET session_id = encode(sha256(convert_to(session_id, 'UTF8')), 'hex')"
    )


def downgrade() -> None:
    """Raw tokens cannot be recovered from hashes: delete all sessions (re-login)."""
    op.execute("DELETE FROM auth_sessions")
