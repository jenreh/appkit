"""The app as a plugin of appkit-host."""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).parents[2]
SITE_ROUTES = {"/login", "/profile", "/admin/users"}
"""Pages of the server, which are the same for all apps."""


@pytest.fixture(scope="module")
def loaded(tmp_path_factory: pytest.TempPathFactory) -> dict[str, Any]:
    """The plugin below ``/appkit``, in a folder without any settings."""
    folder = tmp_path_factory.mktemp("host")
    result = subprocess.run(  # noqa: S603
        [sys.executable, str(Path(__file__).with_name("_plugin_in_host.py")), "data"],
        cwd=folder,
        env={
            "PATH": os.environ["PATH"],
            "HOME": str(folder),
            "PYTHON_DOTENV_DISABLED": "1",
        },
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-3000:]
    return json.loads(result.stdout.splitlines()[-1])


def test_every_module_can_be_imported_without_settings(loaded: dict[str, Any]) -> None:
    assert "appkit_demo.pages.assistant.admin_assistant" in loaded["modules"]


def test_the_plugin_follows_the_contract(loaded: dict[str, Any]) -> None:
    assert loaded["problems"] == []


def test_all_pages_are_there(loaded: dict[str, Any]) -> None:
    assert set(loaded["addresses"]) == {
        "/",
        "/assistant",
        "/assistant/mcp/callback",
        "/image-gallery",
        "/admin/assistant",
        "/admin/image-generators",
        "/examples/copilotkit",
        "/examples/copilotkit-route",
    }


def test_no_page_leads_out_of_the_app(loaded: dict[str, Any]) -> None:
    allowed = ("/appkit/", "/external/", *SITE_ROUTES)
    outside = {
        route: [
            address
            for address in addresses
            if address != "/appkit" and not address.startswith(allowed)
        ]
        for route, addresses in loaded["addresses"].items()
    }

    assert {route: found for route, found in outside.items() if found} == {}
    assert "/appkit/api/assistant/chat" in loaded["addresses"]["/assistant"]
    assert "/appkit/image-gallery" in loaded["addresses"]["/"]


def test_the_roles_belong_to_the_app(loaded: dict[str, Any]) -> None:
    assert "appkit_assistant-basic_models" in loaded["roles"]
    assert all(name.startswith("appkit_") for name in loaded["roles"])
