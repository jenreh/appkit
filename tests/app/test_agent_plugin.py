"""The published agent plugin fits the packages it describes."""

import ast
import importlib
import json
import re
import textwrap
import tomllib
from collections.abc import Iterator
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
PLUGIN = ROOT / "agent-plugin"
SKILLS = sorted(path.parent for path in PLUGIN.glob("skills/*/SKILL.md"))
DOCUMENTS = [
    *sorted(PLUGIN.rglob("*.md")),
    ROOT / "components/appkit-assistant/README.md",
    ROOT / "components/appkit-imagecreator/README.md",
]
PYTHON_BLOCK = re.compile(r"^( *)```python\n(.*?)^\1```", re.MULTILINE | re.DOTALL)
RELATIVE_LINK = re.compile(r"\]\((?!https?://|#)([^)#]+)")


def _name(path: Path) -> str:
    return str(path.relative_to(ROOT))


def _imports(document: Path) -> Iterator[tuple[str, str]]:
    for _indent, block in PYTHON_BLOCK.findall(document.read_text()):
        for node in ast.walk(ast.parse(textwrap.dedent(block))):
            if not isinstance(node, ast.ImportFrom) or node.module is None:
                continue
            if node.module.startswith("appkit_"):
                yield from ((node.module, alias.name) for alias in node.names)


def test_both_manifests_are_equal_and_have_the_project_version() -> None:
    manifest = json.loads((PLUGIN / "plugin.json").read_text())
    claude = json.loads((PLUGIN / ".claude-plugin/plugin.json").read_text())
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]

    assert manifest == claude
    assert manifest["version"] == project["version"]


@pytest.mark.parametrize("skill", SKILLS, ids=lambda path: path.name)
def test_a_skill_is_named_after_its_package(skill: Path) -> None:
    assert f"\nname: {skill.name}\n" in (skill / "SKILL.md").read_text()
    assert (ROOT / "components" / skill.name).is_dir()


@pytest.mark.parametrize("document", DOCUMENTS, ids=_name)
def test_examples_import_what_exists(document: Path) -> None:
    missing = [
        f"{module}.{name}"
        for module, name in _imports(document)
        if not hasattr(importlib.import_module(module), name)
    ]
    assert missing == []


@pytest.mark.parametrize("document", DOCUMENTS, ids=_name)
def test_relative_links_have_a_target(document: Path) -> None:
    links = RELATIVE_LINK.findall(document.read_text())
    assert [link for link in links if not (document.parent / link).exists()] == []
