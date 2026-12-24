"""The models describe the tables the migrations of the app create."""

import pytest
from sqlalchemy import Table
from sqlalchemy.dialects import postgresql

from appkit_commons.database.entities import Base


def _table(name: str) -> Table:
    return Base.metadata.tables[name]


@pytest.mark.parametrize(
    ("table", "column", "expected"),
    [
        ("assistant_ai_models", "api_key", "TEXT"),
        ("assistant_skills", "description", "VARCHAR(5000)"),
        ("assistant_system_prompt", "prompt", "VARCHAR(20000)"),
        ("assistant_user_prompts", "description", "VARCHAR(2000)"),
        ("assistant_user_prompts", "prompt_text", "VARCHAR(20000)"),
    ],
)
def test_column_type(table: str, column: str, expected: str) -> None:
    column_type = _table(table).c[column].type

    assert column_type.compile(dialect=postgresql.dialect()) == expected


@pytest.mark.parametrize(
    ("table", "index", "columns", "unique"),
    [
        ("assistant_mcp_servers", "ix_mcp_server_id", ["id"], False),
        (
            "assistant_mcp_user_token",
            "ix_assistant_mcp_user_token_user_server",
            ["user_id", "mcp_server_id"],
            True,
        ),
    ],
)
def test_index(table: str, index: str, columns: list[str], unique: bool) -> None:
    indexes = {
        i.name: ([c.name for c in i.columns], bool(i.unique))
        for i in _table(table).indexes
    }

    assert indexes.get(index) == (columns, unique)


@pytest.mark.parametrize(
    ("table", "column", "target"),
    [
        ("assistant_file_uploads", "thread_id", "assistant_thread.id"),
        ("assistant_mcp_user_token", "mcp_server_id", "assistant_mcp_servers.id"),
    ],
)
def test_rows_are_deleted_with_their_parent(
    table: str, column: str, target: str
) -> None:
    foreign_keys = _table(table).c[column].foreign_keys

    assert [(key.target_fullname, key.ondelete) for key in foreign_keys] == [
        (target, "CASCADE")
    ]
