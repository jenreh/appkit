"""Lets the command `alembic` work with these revisions. Servers don't use it."""

from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from appkit_apps.standalone import configure_standalone
from appkit_demo.plugin import plugin

from alembic import context

database = configure_standalone(plugin).app.database
with create_engine(database.url, poolclass=NullPool).connect() as connection:
    context.configure(connection=connection)
    with context.begin_transaction():
        context.run_migrations()
