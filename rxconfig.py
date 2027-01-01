"""Settings of Reflex for the app that runs alone."""

from appkit_apps.standalone import reflex_config
from appkit_demo.plugin import plugin

config = reflex_config(
    plugin,
    app_module="appkit_demo.main",
    # Alembic manages the schema and appkit_commons opens the sessions. With an
    # address, Reflex compares models and database at the start and reports changes.
    db_url=None,
    async_db_url=None,
)
