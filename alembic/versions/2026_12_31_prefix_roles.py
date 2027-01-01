"""Give the roles the names they have in appkit-host. Last revision of this folder.

New revisions belong in `appkit_demo/migrations`.

Revision ID: 5d0c7a91e3b6
Revises: 3e7b9c1d5f28
Create Date: 2026-12-31 08:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "5d0c7a91e3b6"  # pragma: allowlist secret
down_revision: str | None = "3e7b9c1d5f28"  # pragma: allowlist secret
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_NEW_NAMES = {
    name: f"appkit_{name}"
    for name in (
        "assistant",
        "assistant-admin",
        "assistant-advanced_models",
        "assistant-basic_models",
        "assistant-file_upload",
        "assistant-perplexity_models",
        "assistant-skill-admin",
        "assistant-web_search",
        "image_gen_admin",
        "image_gen_azure",
        "image_gen_google",
        "image_generator",
        "mcp_advanced",
        "mcp_basic",
    )
}
# The first models of Perplexity asked for a role that never existed.
_CORRECTED = {"perplexity_models": "appkit_assistant-perplexity_models"}

_REQUIRED = [
    ("assistant_ai_models", "requires_role"),
    ("assistant_mcp_servers", "required_role"),
    ("assistant_skills", "required_role"),
    ("imagecreator_generator_models", "required_role"),
]


def upgrade() -> None:
    _rename_required(_NEW_NAMES | _CORRECTED)
    _rename_of_users(_NEW_NAMES)


def downgrade() -> None:
    old_names = {new: old for old, new in _NEW_NAMES.items()}
    _rename_required(old_names)
    _rename_of_users(old_names)


def _rename_required(names: dict[str, str]) -> None:
    for table_name, name in _REQUIRED:
        column = sa.column(name, sa.String())
        table = sa.table(table_name, column)
        for before, after in names.items():
            op.execute(sa.update(table).where(column == before).values({name: after}))


def _rename_of_users(names: dict[str, str]) -> None:
    rename = sa.text(
        "UPDATE auth_users SET roles = array_replace(roles, :before, :after) "
        "WHERE :before = ANY(roles)"
    )
    for before, after in names.items():
        op.execute(rename.bindparams(before=before, after=after))
