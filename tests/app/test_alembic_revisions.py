"""The revisions of the app leave the auth tables and the users to appkit-auth."""

import ast
import re
from pathlib import Path

import pytest

from appkit_auth.database import is_app_name

ROOT = Path(__file__).parents[2]
REVISIONS = [
    *(ROOT / "alembic" / "versions").glob("*.py"),
    *(ROOT / "appkit_demo" / "migrations" / "versions").glob("*.py"),
]
ADDS_USER = re.compile(r"INSERT\s+INTO\s+(public\.)?(auth_users|oauth_user)\b", re.I)

each_revision = pytest.mark.parametrize(
    "revision", sorted(REVISIONS), ids=lambda path: path.stem
)


@each_revision
def test_does_not_define_auth_tables(revision: Path) -> None:
    """A table name on its own is an argument of an operation like create_table."""
    strings = {
        node.value
        for node in ast.walk(ast.parse(revision.read_text(encoding="utf-8")))
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    }

    assert not {name for name in strings if not is_app_name(name, "table", {})}


@each_revision
def test_adds_no_default_account(revision: Path) -> None:
    """`task admin:bootstrap` creates the first administrator from secrets."""
    assert not ADDS_USER.search(revision.read_text(encoding="utf-8"))
