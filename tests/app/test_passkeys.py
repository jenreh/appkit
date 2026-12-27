"""The app offers passkeys: settings per profile and the dialog on its pages."""

from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import reflex as rx
import yaml

from appkit_auth.configuration import PasskeyConfig

from app.components import templates

ROOT = Path(__file__).parents[2]
MARKER = "passkey-prompt-marker"


def _authentication(profile: str) -> dict[str, Any]:
    path = ROOT / "configuration" / profile
    return yaml.safe_load(path.read_text())["app"]["authentication"]


def test_passkeys_fit_the_development_server() -> None:
    authentication = _authentication("config.yaml")
    server_url = authentication["server_url"]

    passkeys = PasskeyConfig(**authentication["passkeys"])

    assert passkeys.allowed_origins(server_url) == ["http://localhost:8080"]


def test_production_replaces_the_localhost_passkey_settings() -> None:
    passkeys = _authentication("config.prod.yaml")["passkeys"]

    assert passkeys["rp_id"] == "secret:mn-passkey-rp-id"
    assert passkeys["origins"] == ["secret:mn-server-endpoint"]


@pytest.mark.parametrize("layout", [templates.authenticated, templates.navbar_layout])
def test_signed_in_pages_suggest_a_passkey(
    layout: Callable[..., Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(templates, "passkey_prompt", lambda: rx.text(MARKER))
    monkeypatch.setattr(rx, "page", lambda **_: lambda page: page)

    page = layout(route="/passkey-test")(lambda: rx.text("content"))

    assert MARKER in str(page())
