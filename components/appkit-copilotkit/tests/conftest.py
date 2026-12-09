"""Fixtures: a scripted pydantic-ai agent behind the runtime router."""

from collections.abc import Iterator

import pytest
from _copilotkit_test_support import make_agent
from fastapi import FastAPI
from fastapi.testclient import TestClient

from appkit_copilotkit.backend.runtime import (
    AgentRegistration,
    AgentRegistry,
    RunTracker,
    create_copilotkit_router,
)
from appkit_user.authentication.backend.models import User
from appkit_user.authentication.http_guard import require_session


@pytest.fixture
def registry() -> AgentRegistry:
    reg = AgentRegistry()
    reg.register(
        AgentRegistration(agent_id="default", agent=make_agent(), description="Test")
    )
    return reg


@pytest.fixture
def tracker() -> RunTracker:
    return RunTracker()


@pytest.fixture
def current_user() -> dict[str, User]:
    return {"user": User(id=1, name="Alice", is_verified=True)}


@pytest.fixture
def client(
    registry: AgentRegistry, tracker: RunTracker, current_user: dict[str, User]
) -> Iterator[TestClient]:
    app = FastAPI()
    app.include_router(create_copilotkit_router(registry, tracker=tracker))
    app.dependency_overrides[require_session] = lambda: current_user["user"]
    with TestClient(app) as test_client:
        yield test_client
