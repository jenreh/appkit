"""Settings that were imported for appkit-host are the same as in the YAML files."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

from tests.app._database import POSTGRES_URL, ROOT, new_database

pytestmark = pytest.mark.skipif(
    not os.environ.get(POSTGRES_URL), reason=f"{POSTGRES_URL} is not set"
)

COMPARE = """
import os
store = os.environ.pop("CONFIG_STORE")  # first the files
from appkit_apps.standalone import configure_standalone
from appkit_commons.configuration.parts import load_part
from appkit_commons.registry import service_registry
from appkit_demo.plugin import plugin

configure_standalone(plugin)
alone = service_registry().get(plugin.config_model)
os.environ["CONFIG_STORE"] = store
hosted = load_part(plugin.config_model, plugin.slug)
print("equal" if hosted == alone else "different", hosted.model_fields_set != set())
"""


def in_host(url: str, folder: Path, *command: str) -> str:
    # The names of all secrets start with the slug of the app there.
    secrets = {
        f"APPKIT_{name}": value
        for name, value in os.environ.items()
        if name.startswith("MN_")
    }
    result = subprocess.run(  # noqa: S603
        [sys.executable, *command],
        cwd=folder,
        env=os.environ
        | secrets
        | {"CONFIG_STORE": "postgres", "CONFIG_DATABASE_URL": url},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-3000:]
    return result.stdout


@pytest.mark.parametrize("profile", ["local", "prod"])
def test_an_import_changes_no_setting(
    profile: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PROFILES", profile)
    with new_database() as engine:
        url = engine.url.render_as_string(hide_password=False)
        config = "from appkit_commons.cli.config import main; main()"
        arguments = ("import", "--app", "appkit", "--profile", profile)
        in_host(url, ROOT, "-c", config, *arguments, "configuration")

        assert in_host(url, ROOT, "-c", COMPARE).splitlines()[-1] == "equal True"
