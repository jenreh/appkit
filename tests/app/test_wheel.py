"""What other programs get when they install the app."""

import subprocess
import zipfile
from importlib.metadata import entry_points
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]


@pytest.fixture(scope="module")
def files(tmp_path_factory: pytest.TempPathFactory) -> set[str]:
    folder = tmp_path_factory.mktemp("wheel")
    subprocess.run(  # noqa: S603
        ["uv", "build", "--wheel", "--out-dir", str(folder), str(ROOT)],  # noqa: S607
        check=True,
        capture_output=True,
    )
    return set(zipfile.ZipFile(next(folder.glob("*.whl"))).namelist())


def test_the_wheel_contains_the_pages(files: set[str]) -> None:
    assert {
        "appkit_demo/main.py",
        "appkit_demo/pages/index.py",
        "appkit_demo/pages/assistant/assistant.py",
    } <= files


def test_the_wheel_contains_revisions_and_images(files: set[str]) -> None:
    assert {
        "appkit_demo/migrations/versions/0001_baseline.py",
        "appkit_demo/migrations/baseline/schema.sql",
        "appkit_demo/assets/img/appkit_logo.svg",
        "appkit_demo/assets/styles/anime.webp",
    } <= files


def test_a_host_finds_the_plugin() -> None:
    (entry,) = entry_points(group="appkit.apps", name="appkit")

    assert entry.value == "appkit_demo.plugin:plugin"


def test_the_wheel_contains_the_favicon_declared_by_the_plugin(files: set[str]) -> None:
    (entry,) = entry_points(group="appkit.apps", name="appkit")
    favicon = entry.load().favicon

    assert favicon
    package, _, resource = favicon.partition(":")
    assert f"{package.replace('.', '/')}/{resource}" in files


def test_the_wheel_has_only_the_package_of_the_app(files: set[str]) -> None:
    """A second top-level package such as `app` would collide with other apps."""
    names = {name.partition("/")[0] for name in files}

    assert {name for name in names if not name.endswith(".dist-info")} == {
        "appkit_demo"
    }
