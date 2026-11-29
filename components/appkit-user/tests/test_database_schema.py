"""Tests for creating the appkit-user tables."""

import io
from collections.abc import Callable

import pytest
from sqlalchemy import (
    Column,
    Connection,
    Integer,
    Table,
    create_engine,
    inspect,
)
from sqlalchemy.engine import Engine

from appkit_commons.database.entities import Base
from appkit_user.authentication.backend.database import (
    UserEntity,
    create_user_tables,
    drop_user_tables,
)

from alembic import op
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext

TABLES = {
    "auth_users",
    "auth_sessions",
    "auth_oauth_accounts",
    "auth_oauth_states",
    "auth_password_reset_tokens",
    "auth_password_history",
    "auth_password_reset_requests",
    "auth_login_throttle",
}


@pytest.fixture
def engine() -> Engine:
    return create_engine("sqlite://")


def test_creates_every_appkit_user_table(engine: Engine) -> None:
    with engine.begin() as connection:
        created = create_user_tables(connection)

    assert set(created) == TABLES
    assert set(inspect(engine).get_table_names()) == TABLES


def test_leaves_other_tables_of_the_shared_metadata_alone(engine: Engine) -> None:
    foreign = Table("app_own_table", Base.metadata, Column("id", Integer))
    try:
        with engine.begin() as connection:
            create_user_tables(connection)
    finally:
        Base.metadata.remove(foreign)

    assert not inspect(engine).has_table("app_own_table")


def test_creates_only_the_missing_tables_and_keeps_data(engine: Engine) -> None:
    with engine.begin() as connection:
        UserEntity.metadata.tables["auth_users"].create(connection)
        connection.exec_driver_sql(
            "INSERT INTO auth_users (email, is_verified, is_admin, is_active, "
            "needs_password_reset, roles) VALUES ('a@example.com', 1, 0, 1, 0, '[]')"
        )
        created = create_user_tables(connection)

    with engine.connect() as connection:
        emails = connection.exec_driver_sql("SELECT email FROM auth_users").all()
    assert set(created) == TABLES - {"auth_users"}
    assert emails == [("a@example.com",)]


def test_a_second_run_creates_nothing(engine: Engine) -> None:
    with engine.begin() as connection:
        create_user_tables(connection)
        assert create_user_tables(connection) == []


def test_creates_the_rate_limit_indexes(engine: Engine) -> None:
    with engine.begin() as connection:
        create_user_tables(connection)

    indexes = {
        index["name"]
        for index in inspect(engine).get_indexes("auth_password_reset_requests")
    }
    assert {
        "idx_password_reset_requests_email_created",
        "idx_password_reset_requests_created",
    } <= indexes


def test_avatar_url_holds_long_provider_urls() -> None:
    assert UserEntity.__table__.c.avatar_url.type.length == 1500


def test_runs_inside_an_alembic_migration(engine: Engine) -> None:
    with engine.begin() as connection:
        with Operations.context(MigrationContext.configure(connection)):
            create_user_tables(op.get_bind())
            created = set(inspect(connection).get_table_names())
            drop_user_tables(op.get_bind())
        left = inspect(connection).get_table_names()

    assert created == TABLES
    assert left == []


def test_drop_keeps_other_tables_and_tolerates_missing_ones(engine: Engine) -> None:
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE app_own_table (id INTEGER)")
        UserEntity.metadata.tables["auth_users"].create(connection)
        drop_user_tables(connection)

    assert inspect(engine).get_table_names() == ["app_own_table"]


@pytest.mark.parametrize(
    ("migrate", "statement"),
    [(create_user_tables, "CREATE TABLE"), (drop_user_tables, "DROP TABLE")],
)
def test_offline_alembic_migration_writes_the_sql(
    migrate: Callable[[Connection], object], statement: str
) -> None:
    sql = io.StringIO()
    context = MigrationContext.configure(
        dialect_name="postgresql", opts={"as_sql": True, "output_buffer": sql}
    )

    with Operations.context(context):
        migrate(op.get_bind())

    for table in TABLES:
        assert f"{statement} {table}" in sql.getvalue()
