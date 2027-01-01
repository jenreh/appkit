"""Imports inside the package go in one direction."""

import ast
from pathlib import Path

import pytest

import appkit_copilotkit_demo

PACKAGE = appkit_copilotkit_demo.__name__
ROOT = Path(appkit_copilotkit_demo.__file__).parent
DEMO_FOLDERS = sorted(path.parent.name for path in ROOT.glob("*/agent.py"))
LAYERS = {"agent": 1, "state": 2, "ui": 3}
"""Every other module of a demo is a domain module: layer 0."""


def _imports(path: Path) -> set[str]:
    """Modules that ``path`` imports, as dotted names."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.add(node.module)
    return found


def _internal(path: Path) -> list[list[str]]:
    prefix = f"{PACKAGE}."
    return [
        name.removeprefix(prefix).split(".")
        for name in _imports(path)
        if name.startswith(prefix)
    ]


def test_the_package_does_not_import_the_app() -> None:
    for path in ROOT.rglob("*.py"):
        assert not {
            name for name in _imports(path) if name.split(".")[0] == "appkit_demo"
        }


def test_shared_knows_no_demo() -> None:
    for path in (ROOT / "shared").glob("*.py"):
        assert all(parts[0] == "shared" for parts in _internal(path)), path


@pytest.mark.parametrize("demo", DEMO_FOLDERS)
def test_a_demo_uses_only_itself_and_shared(demo: str) -> None:
    for path in (ROOT / demo).glob("*.py"):
        assert all(parts[0] in {demo, "shared"} for parts in _internal(path)), path


@pytest.mark.parametrize("demo", DEMO_FOLDERS)
def test_layers_only_point_down(demo: str) -> None:
    for path in (ROOT / demo).glob("*.py"):
        layer = LAYERS.get(path.stem, 0)
        for parts in _internal(path):
            if parts[0] == demo and len(parts) > 1:
                assert LAYERS.get(parts[1], 0) <= layer, f"{path} imports {parts}"
