"""Loads the app like a host that is just being built: no settings, no secrets.

Runs in a process of its own, because the plugin gives its roles other names.
"""

import importlib
import json
import pkgutil
import re
import sys
from pathlib import Path

import reflex as rx
from reflex_base.registry import RegistrationContext

RegistrationContext.ensure_context()._set_config(  # noqa: SLF001
    rx.Config(app_name="host", api_url="http://api.test")
)

from appkit_apps import AppContext  # noqa: E402
from appkit_apps.checks import loaded_problems, plugin_problems  # noqa: E402
from appkit_commons.registry import service_registry  # noqa: E402
from appkit_demo.plugin import plugin  # noqa: E402
from appkit_user.configuration import AuthenticationConfiguration  # noqa: E402

# All that a host has during a build, because appkit-user reads it at import.
service_registry().register(
    AuthenticationConfiguration(server_url="http://localhost", server_port=8080)
)

from appkit_apps.loading import load_app  # noqa: E402

_ADDRESS = re.compile(r"[\"'`](?:http://api\.test)?(/[a-z][\w./-]*)")


def main(data_dir: str) -> None:
    context = AppContext(
        slug=plugin.slug,
        root=f"/{plugin.slug}",
        data_dir=Path(data_dir),
        storage_prefix=f"{plugin.slug}_",
        read_secret=lambda name: f"value of {name}",
    )
    app = load_app(plugin, context, only_pages=True)
    package = importlib.import_module("appkit_demo")
    modules = [
        name
        for _, name, _ in pkgutil.walk_packages(package.__path__, "appkit_demo.")
        # `main` starts the app alone, and revisions are run by Alembic.
        if name != "appkit_demo.main" and ".migrations" not in name
    ]
    for name in modules:
        importlib.import_module(name)
    drawn = {}
    for page in app.pages:
        content = page.content()
        text = str(page.template(content) if page.template else content)
        drawn[page.route] = sorted(set(_ADDRESS.findall(text)))
    sys.stdout.write(
        json.dumps(
            {
                "modules": modules,
                "problems": plugin_problems(plugin, []) + loaded_problems(app, []),
                "addresses": drawn,
                "stylesheets": list(app.stylesheets),
                "roles": [role.name for role in plugin.roles],
            }
        )
    )


if __name__ == "__main__":
    main(sys.argv[1])
