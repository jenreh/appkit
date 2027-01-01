import logging

from sqlalchemy import Connection, create_engine, inspect, pool
from sqlalchemy.dialects.postgresql.base import ischema_names
from sqlalchemy.sql.schema import SchemaItem

from appkit_apps.standalone import configure_standalone
from appkit_assistant.files.entities import Vector
from appkit_auth.database import is_app_object
from appkit_commons.database.entities import Base
from appkit_demo.plugin import plugin

from alembic import context
from alembic.runtime.migration import MigrationContext

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

configuration = configure_standalone(plugin)

# SQLAlchemy does not know the type of pgvector. The dimension is not compared.
ischema_names["vector"] = lambda *_: Vector()  # ty: ignore[invalid-assignment]

logger = logging.getLogger("alembic.env")

# add your model's MetaData object here
# for 'autogenerate' support
# from myapp import mymodel
# target_metadata = mymodel.Base.metadata

target_metadata = [Base.metadata]

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def get_database_url() -> str:
    """Get database URL, trying multiple sources."""

    database = configuration.app.database
    if database is None:
        raise RuntimeError("Database configuration is missing")
    return database.url


def include_object(
    obj: SchemaItem,
    name: str | None,
    type_: str,
    reflected: bool,
    compare_to: SchemaItem | None,
) -> bool:
    # The auth_* tables belong to appkit-auth, which migrates them itself
    if not is_app_object(obj, name, type_, reflected, compare_to):
        return False

    # Exclude specific tables
    if type_ == "table" and name in [
        "hours_employee_booking",
        "server",
        "hours_import_summary",
        "aggregated_usage_data",
        "aggregated_usage_data_monthly",
        "userrights",
        "hours_project_numbers",
    ]:
        return False

    # Skip tables that are reflected but not in our metadata
    if type_ == "table" and reflected and compare_to is None:
        return False

    # Skip indexes on excluded tables
    return not (
        type_ == "index"
        and getattr(getattr(obj, "table", None), "name", None)
        in [
            "hours_employee_booking",
            "server",
            "hours_import_summary",
            "aggregated_usage_data",
            "aggregated_usage_data_monthly",
            "userrights",
            "hours_project_numbers",
        ]
    )


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """

    url = get_database_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def _uses_this_history(connection: Connection) -> bool:
    """New and upgraded databases use the ones in `appkit_demo/migrations`."""
    if not inspect(connection).has_table("alembic_version"):
        return False
    applied = MigrationContext.configure(connection).get_current_heads()
    known = {script.revision for script in context.script.walk_revisions()}
    return set(applied) <= known


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    url = get_database_url()
    connectable = create_engine(
        url,
        poolclass=pool.NullPool,
    )

    # A connection of its own: Alembic does not commit a transaction it finds open.
    with connectable.connect() as connection:
        if not _uses_this_history(connection):
            logger.info("The database does not use the old revisions")
            return

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_object=include_object,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
