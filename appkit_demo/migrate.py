"""Creates or upgrades the tables of an app that runs alone.

Start it with `python -m appkit_demo.migrate`. In appkit-host the host does this.
"""

from typing import Final

from appkit_apps.standalone import migrate_standalone
from appkit_demo.plugin import plugin

LAST_OLD_REVISION: Final = "5d0c7a91e3b6"  # pragma: allowlist secret
"""End of the history in the folder `alembic`, which `0001_baseline` replaces."""

if __name__ == "__main__":
    migrate_standalone(plugin, replaces=LAST_OLD_REVISION)
