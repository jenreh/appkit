"""The app offers passkeys: settings per profile."""

from pathlib import Path
from typing import Any

import yaml

from appkit_auth.configuration import PasskeyConfig

ROOT = Path(__file__).parents[2]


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
