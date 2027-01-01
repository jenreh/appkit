"""The tables of the app: a new database, and one of the time before the plugin."""

import json
import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine, inspect, select, text
from sqlalchemy import column as sql_column
from sqlalchemy import table as sql_table

from appkit_imagecreator.backend.models import ImageGeneratorModel
from tests.app._database import POSTGRES_URL, new_database, run, schema_of

TABLES: list[str] = json.loads(
    Path(__file__).with_name("baseline").joinpath("local.json").read_text("utf-8")
)["tables"]
LAST_BEFORE_ROLES = "3e7b9c1d5f28"  # pragma: allowlist secret

pytestmark = pytest.mark.skipif(
    not os.environ.get(POSTGRES_URL), reason=f"{POSTGRES_URL} is not set"
)

STORED_ROLES = {
    "assistant_ai_models": "requires_role",
    "assistant_mcp_servers": "required_role",
    "assistant_skills": "required_role",
    "imagecreator_generator_models": "required_role",
}


def migrate(engine: Engine) -> None:
    """What `start.sh` does."""
    for command in (
        ("alembic", "-n", "old", "upgrade", "head"),
        ("appkit_demo.migrate",),
    ):
        result = run(engine, *command)
        assert result.returncode == 0, result.stderr[-3000:]


@pytest.fixture(scope="module")
def new() -> Iterator[Engine]:
    with new_database() as engine:
        migrate(engine)
        yield engine


@pytest.fixture(scope="module")
def old() -> Iterator[Engine]:
    """A database that was in use, with a user and roles, and then upgraded."""
    with new_database() as engine:
        with engine.begin() as connection:
            # Without the table, the database counts as a new one.
            connection.execute(
                text("CREATE TABLE alembic_version (version_num varchar(32) NOT NULL)")
            )
        result = run(engine, "alembic", "-n", "old", "upgrade", LAST_BEFORE_ROLES)
        assert result.returncode == 0, result.stderr[-3000:]
        with engine.begin() as connection:
            connection.execute(
                text(
                    "INSERT INTO auth_users (email, name, roles, is_active, "
                    "is_verified, is_admin, needs_password_reset) VALUES "
                    "('a@example.com', 'A', "
                    "'{assistant,mcp_basic,image_generator,other}', "
                    "true, true, false, false)"
                )
            )
            connection.execute(
                text(
                    "INSERT INTO assistant_mcp_servers "
                    "(name, url, headers, auth_type, required_role) VALUES "
                    "('one', 'http://example.com', '', 'none', 'mcp_advanced'), "
                    "('two', 'http://example.com', '', 'none', NULL)"
                )
            )
            connection.execute(
                text("UPDATE imagecreator_generator_models SET required_role = :role"),
                {"role": "image_gen_google"},
            )
        migrate(engine)
        yield engine


def test_a_new_database_has_only_own_tables_and_those_of_the_login(new: Engine) -> None:
    names = inspect(new).get_table_names()

    assert {name for name in names if not name.startswith("auth_")} == {
        *TABLES,
        "alembic_version",
    }


def test_the_first_revision_creates_what_all_old_ones_did(
    new: Engine, old: Engine
) -> None:
    assert schema_of(new, TABLES) == schema_of(old, TABLES)


def test_an_existing_database_goes_on_with_the_new_history(
    new: Engine, old: Engine
) -> None:
    revision = text("SELECT version_num FROM alembic_version")
    with new.connect() as first, old.connect() as second:
        assert first.scalar(revision) == second.scalar(revision)


def test_users_keep_their_access(old: Engine) -> None:
    with old.connect() as connection:
        roles = connection.scalar(
            text("SELECT roles FROM auth_users WHERE email = 'a@example.com'")
        )
        servers = connection.execute(
            text("SELECT name, required_role FROM assistant_mcp_servers ORDER BY name")
        ).all()

    assert roles == [
        "appkit_assistant",
        "appkit_mcp_basic",
        "appkit_image_generator",
        "other",
    ]
    assert [tuple(row) for row in servers] == [
        ("one", "appkit_mcp_advanced"),
        ("two", None),
    ]


@pytest.mark.parametrize("database", ["new", "old"])
def test_stored_roles_exist(database: str, request: pytest.FixtureRequest) -> None:
    from appkit_demo.roles import role_definitions  # noqa: PLC0415

    known = {role.name for role in role_definitions()}
    engine: Engine = request.getfixturevalue(database)
    with engine.connect() as connection:
        for table, column in STORED_ROLES.items():
            query = select(sql_column(column)).select_from(sql_table(table))
            stored = set(connection.scalars(query))
            assert stored - {None} <= known, table


def test_both_databases_offer_the_same_models(new: Engine, old: Engine) -> None:
    models = text(
        "SELECT model_id, text, icon, model, processor_type, stream, temperature, "
        "supports_tools, supports_attachments, supports_search, supports_skills, "
        "active, requires_role FROM assistant_ai_models ORDER BY id"
    )
    generators = text(
        "SELECT model_id, model, label, processor_type, extra_config::text, active "
        "FROM imagecreator_generator_models ORDER BY id"
    )
    prompts = text("SELECT name, prompt, version, user_id FROM assistant_system_prompt")
    with new.connect() as first, old.connect() as second:
        for query in (models, generators, prompts):
            rows = first.execute(query).all()
            assert rows
            assert rows == second.execute(query).all()


@pytest.mark.parametrize("database", ["new", "old"])
def test_the_app_can_read_the_encrypted_keys(
    database: str, request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = ImageGeneratorModel.__table__.c.api_key
    # The key of the command that wrote them.
    monkeypatch.setattr(key.type, "_key", os.environ["MN_DB_ENCRYPTION_KEY"])
    engine: Engine = request.getfixturevalue(database)
    with engine.connect() as connection:
        assert set(connection.scalars(select(key))) == {"PLACEHOLDER"}


def test_can_be_repeated(new: Engine) -> None:
    before = schema_of(new, TABLES)

    migrate(new)

    assert schema_of(new, TABLES) == before
