"""The app still runs alone as before it became an app of appkit-host.

The files next to `_describe.py` were recorded with the code before that change.
`with_intended_changes` names everything that differs since then.
"""

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).parents[2]
BASELINE = Path(__file__).parent / "baseline"
SETTINGS = (
    "AuthenticationConfiguration",
    "AssistantConfig",
    "CopilotKitConfig",
    "ImageGeneratorConfig",
    "DatabaseConfig",
    "ReflexConfig",
)


def describe(profile: str) -> dict[str, Any]:
    result = subprocess.run(  # noqa: S603
        [sys.executable, str(BASELINE / "_describe.py"), *SETTINGS],
        cwd=ROOT,
        env=os.environ | {"PROFILES": profile, "PYTHONPATH": str(ROOT)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-2000:]
    return json.loads(result.stdout)


def with_intended_changes(before: dict[str, Any], profile: str) -> dict[str, Any]:
    # Roles start with the slug, so that they are unique in a host.
    before["roles"] = sorted(
        ["appkit_user", *(f"appkit_{name}" for name in before["roles"])]
    )
    # The page belongs to appkit-apps now.
    before["pages"]["/admin/users"] = "Benutzerverwaltung"
    # "*" let every website call the server as the signed-in user.
    before["reflex"]["cors_allowed_origins"] = {
        "local": ["http://localhost", "http://localhost:8080"],
        "prod": ["https://appkit.example.com"],
    }[profile]
    if profile == "prod":
        # Before, it stayed the text "secret:mn-server-endpoint".
        before["settings"]["AuthenticationConfiguration"]["server_url"] = (
            "https://appkit.example.com"
        )
    # New in appkit-commons 2.2.
    before["settings"]["DatabaseConfig"]["search_path"] = None
    return before


@pytest.mark.parametrize("profile", ["local", "prod"])
def test_runs_alone_as_before(profile: str) -> None:
    before = json.loads((BASELINE / f"{profile}.json").read_text(encoding="utf-8"))

    assert describe(profile) == with_intended_changes(before, profile)
