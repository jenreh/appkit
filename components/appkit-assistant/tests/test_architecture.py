"""Which part may import what; see the rules in the README."""

import ast
from pathlib import Path

import pytest

import appkit_assistant

ROOT = Path(appkit_assistant.__file__).parent
PACKAGE = appkit_assistant.__name__
SDKS = ("openai", "anthropic", "google.genai")
UI = tuple(
    f"{PACKAGE}.{part}" for part in ("ui", "state", "components", "bridge", "texts")
)


def imports_of(path: Path) -> set[str]:
    found = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            found |= {alias.name for alias in node.names}
        elif isinstance(node, ast.ImportFrom) and node.module:
            found |= {f"{node.module}.{alias.name}" for alias in node.names}
    return found


def breaches(
    part: str, forbidden: tuple[str, ...], *, but: tuple[str, ...] = ()
) -> list[str]:
    return [
        f"{path.relative_to(ROOT)} imports {name}"
        for path in sorted((ROOT / part).rglob("*.py"))
        if not path.relative_to(ROOT).as_posix().startswith(but)
        for name in sorted(imports_of(path))
        if name.startswith(tuple(f"{prefix}." for prefix in forbidden))
        or name in forbidden
    ]


def test_only_the_providers_know_a_provider_sdk() -> None:
    skill_upload = "backend/services/skill_service.py"
    assert breaches(".", SDKS, but=("chat/providers/", skill_upload)) == []


@pytest.mark.parametrize("part", ["backend", "chat", "files"])
def test_the_backend_does_not_know_the_page(part: str) -> None:
    assert breaches(part, UI) == []


def test_files_do_not_know_the_chat() -> None:
    assert breaches("files", (f"{PACKAGE}.chat",)) == []
