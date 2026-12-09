"""Fixtures for the app's example pages."""

from collections.abc import Callable

import httpx
import pytest
from _route_test_support import failing_handler, osrm_handler

from app import route_planner


def _patch(
    monkeypatch: pytest.MonkeyPatch,
    handler: Callable[[httpx.Request], httpx.Response],
) -> list[httpx.Request]:
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    monkeypatch.setattr(
        route_planner,
        "routing_client",
        lambda: httpx.AsyncClient(transport=httpx.MockTransport(record)),
    )
    return seen


@pytest.fixture
def road_routing(monkeypatch: pytest.MonkeyPatch) -> list[httpx.Request]:
    """Route requests answered by a fake OSRM server; returns the requests."""
    return _patch(monkeypatch, osrm_handler)


@pytest.fixture
def broken_routing(monkeypatch: pytest.MonkeyPatch) -> list[httpx.Request]:
    """Route requests that fail with HTTP 503."""
    return _patch(monkeypatch, failing_handler)
