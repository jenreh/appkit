"""Test helpers for apps that can be served below a path prefix."""

import pytest


def set_public_path_prefix(monkeypatch: pytest.MonkeyPatch, prefix: str) -> None:
    """Serve the app below ``prefix`` for one test ("" for the site root)."""
    from reflex.config import get_config  # noqa: PLC0415

    monkeypatch.setattr(get_config(), "frontend_path", prefix)
