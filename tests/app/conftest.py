"""Fixtures for the app's example pages."""

from collections.abc import Callable

import httpx2
import pytest
from _model_test_support import EXAMPLE_MODEL, ModelScript
from _route_test_support import failing_handler, web_handler
from pydantic_ai.models import Model

from appkit_auth.users import User
from appkit_copilotkit_assistant.chat.models import ChatModel

from app import copilotkit_model, route_planner


def _patch(
    monkeypatch: pytest.MonkeyPatch,
    handler: Callable[[httpx2.Request], httpx2.Response],
) -> list[httpx2.Request]:
    seen: list[httpx2.Request] = []

    def record(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return handler(request)

    monkeypatch.setattr(
        route_planner,
        "http_client",
        lambda: httpx2.AsyncClient(transport=httpx2.MockTransport(record)),
    )
    return seen


@pytest.fixture
def road_routing(monkeypatch: pytest.MonkeyPatch) -> list[httpx2.Request]:
    """Fake routing and place search servers; returns the requests."""
    return _patch(monkeypatch, web_handler)


@pytest.fixture
def broken_routing(monkeypatch: pytest.MonkeyPatch) -> list[httpx2.Request]:
    """Routing and place search that fail with HTTP 503."""
    return _patch(monkeypatch, failing_handler)


@pytest.fixture
def script(monkeypatch: pytest.MonkeyPatch) -> ModelScript:
    """Replaces the model; queue the tool calls it should make."""
    played = ModelScript()

    async def available(_user: User) -> list[ChatModel]:
        return [EXAMPLE_MODEL]

    def language_model(_model: ChatModel) -> Model:
        return played.model()

    monkeypatch.setattr(copilotkit_model, "available_models", available)
    monkeypatch.setattr(copilotkit_model, "language_model", language_model)
    return played
