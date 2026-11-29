"""Create and drop the appkit-user database tables.

In an Alembic migration:

    def upgrade() -> None:
        create_user_tables(op.get_bind())

    def downgrade() -> None:
        drop_user_tables(op.get_bind())

Only missing tables are created. Existing tables are never altered, so schema
changes of a newer appkit-user version still need a migration in the app.
"""

import logging

from sqlalchemy import Connection, Table, inspect
from sqlalchemy.engine.mock import MockConnection

from appkit_commons.database.entities import Base
from appkit_commons.database.session import get_asyncdb_session
from appkit_user.authentication.backend.database.entities import (
    LoginThrottleEntity,
    OAuthAccountEntity,
    OAuthStateEntity,
    PasswordHistoryEntity,
    PasswordResetRequestEntity,
    PasswordResetTokenEntity,
    UserEntity,
    UserSessionEntity,
)

logger = logging.getLogger(__name__)

_ENTITIES: tuple[type[Base], ...] = (
    UserEntity,
    UserSessionEntity,
    OAuthAccountEntity,
    OAuthStateEntity,
    PasswordResetTokenEntity,
    PasswordHistoryEntity,
    PasswordResetRequestEntity,
    LoginThrottleEntity,
)


def _user_tables() -> list[Table]:
    # `Base.metadata` also holds the tables of the app and of other packages.
    return [Base.metadata.tables[e.__tablename__] for e in _ENTITIES]


def _is_offline(connection: Connection) -> bool:
    """`alembic upgrade --sql` only writes SQL, so there is nothing to inspect."""
    return isinstance(connection, MockConnection)


def create_user_tables(connection: Connection) -> list[str]:
    """Create the missing appkit-user tables and return their names.

    Runs in the caller's transaction. In an Alembic migration, pass
    `op.get_bind()`. In offline mode the SQL for all tables is written.
    """
    tables = _user_tables()
    if not _is_offline(connection):
        inspector = inspect(connection)
        tables = [t for t in tables if not inspector.has_table(t.name, schema=t.schema)]
    Base.metadata.create_all(connection, tables=tables, checkfirst=False)

    names = [t.name for t in tables]
    if names:
        logger.info("Created tables: %s", ", ".join(names))
    else:
        logger.info("All appkit-user tables exist, nothing to do")
    return names


def drop_user_tables(connection: Connection) -> None:
    """Drop all appkit-user tables **and their data**, for an Alembic downgrade.

    Fails if tables of the app still reference them: drop those first.
    """
    Base.metadata.drop_all(
        connection, tables=_user_tables(), checkfirst=not _is_offline(connection)
    )
    logger.info("Dropped the appkit-user tables")


async def init_user_database() -> list[str]:
    """Create the missing appkit-user tables in the configured database.

    Needs a registered `DatabaseConfig`. Safe to run repeatedly.
    """
    async with get_asyncdb_session() as session:
        connection = await session.connection()
        return await connection.run_sync(create_user_tables)
