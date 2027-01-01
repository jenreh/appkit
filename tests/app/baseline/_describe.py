"""Prints how the app behaves when it runs alone, as JSON.

Runs in a process of its own, because settings and pages exist once per process.
"""

import importlib
import json
import logging
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import reflex as rx
from pydantic import BaseModel
from reflex.istate.storage import ClientStorageBase

from appkit_auth.access import AccessPolicy
from appkit_auth.database import is_app_name
from appkit_commons.database.entities import Base
from appkit_commons.registry import service_registry
from rxconfig import config

_REFLEX = (
    "api_url",
    "backend_port",
    "cors_allowed_origins",
    "deploy_url",
    "frontend_path",
    "frontend_port",
    "trusted_proxy_hops",
)


def _pages(app: rx.App) -> dict[str, str]:
    app._apply_decorated_pages()  # noqa: SLF001
    pages = app._unevaluated_pages.values()  # noqa: SLF001
    return {f"/{page.route}".replace("/index", "/"): str(page.title) for page in pages}


def _rest_routes(app: rx.App) -> list[str]:
    transformers = app.api_transformer
    api = transformers[0] if isinstance(transformers, list | tuple) else transformers
    return sorted(
        f"{method.upper()} {path}"
        for path, methods in api.openapi()["paths"].items()
        for method in methods
    )


def _roles() -> list[str]:
    return sorted(service_registry().get(AccessPolicy).role_names)


def _start_commands() -> list[str]:
    """The lines that start the server, from the script or the tasks."""
    files = [Path("start.sh"), *Path("taskfiles").glob("*.yml")]
    lines = [line for f in files if f.exists() for line in f.read_text().splitlines()]
    return sorted(line.strip() for line in lines if "reflex run" in line)


def _states(state: type[rx.state.BaseState]) -> Iterator[type[rx.state.BaseState]]:
    yield state
    for child in state.get_substates():
        yield from _states(child)


def _storage_keys() -> list[str]:
    return sorted(
        {
            field.default.name or f"{state.get_full_name()}.{name}"
            for state in _states(rx.State)
            for name, field in state.get_fields().items()
            if isinstance(field.default, ClientStorageBase)
        }
    )


def _settings(names: list[str]) -> dict[str, Any]:
    found = {
        kind.__name__: service_registry().get(kind)
        for kind in service_registry().list_registered()
        if kind.__name__ in names and issubclass(kind, BaseModel)
    }
    # The database address holds the password, and its parts are listed anyway.
    return {
        name: found[name].model_dump(mode="json", exclude={"url"}) for name in names
    }


def main(names: list[str]) -> None:
    module = config.app_module_import or f"{config.app_name}.{config.app_name}"
    app = importlib.import_module(module).app
    result = {
        "reflex": {name: getattr(config, name) for name in _REFLEX},
        "pages": dict(sorted(_pages(app).items())),
        "rest": _rest_routes(app),
        "roles": _roles(),
        "start": _start_commands(),
        "storage_keys": _storage_keys(),
        "tables": sorted(
            name for name in Base.metadata.tables if is_app_name(name, "table", {})
        ),
        "settings": _settings(names),
    }
    sys.stdout.write(json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False))


if __name__ == "__main__":
    logging.disable()
    main(sys.argv[1:])
