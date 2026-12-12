"""A2UI action endpoint against a real in-process FastMCP 4 server."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

import appkit_assistant.backend.api.mcp_a2ui_api as api
from appkit_assistant.backend.schemas import MCPAuthType
from appkit_assistant.backend.services.a2ui_mcp_service import A2uiMcpService
from appkit_user.authentication.backend.models import User

from .test_a2ui_fixture_server import ACTIONS, serve

PAYLOAD = {
    "name": "refresh",
    "surfaceId": "dash",
    "sourceComponentId": "b",
    "timestamp": "2026-01-01T00:00:00Z",
    "context": {},
}


@pytest.fixture(autouse=True)
def _fresh(monkeypatch: pytest.MonkeyPatch) -> None:
    A2uiMcpService._a2ui_tool_cache.clear()
    A2uiMcpService._template_cache.clear()
    ACTIONS.clear()
    monkeypatch.setattr(api, "_service", A2uiMcpService())


def _server(url: str, role: str | None = None, active: bool = True) -> MagicMock:
    s = MagicMock()
    s.id, s.name, s.url = 3, "F", url
    s.auth_type, s.headers = MCPAuthType.NONE, "{}"
    s.required_role, s.active = role, active
    return s


def _user(roles: list[str] | None = None) -> User:
    return User(id=5, name="T", email="t@example.com", roles=roles or [])


@pytest.mark.asyncio
async def test_action_round_trip() -> None:
    async with serve() as url:
        with patch.object(api, "_get_server", AsyncMock(return_value=_server(url))):
            resp = await api.post_action(3, api.ActionRequest(payload=PAYLOAD), _user())
    assert resp.messages[0]["updateDataModel"]["value"] == "Refreshed"
    assert ACTIONS[0].name == "refresh"


@pytest.mark.asyncio
async def test_role_and_inactive_are_denied() -> None:
    async with serve() as url:
        for server in (_server(url, role="admin"), _server(url, active=False)):
            with (
                patch.object(api, "_get_server", AsyncMock(return_value=server)),
                pytest.raises(HTTPException) as exc,
            ):
                await api.post_action(3, api.ActionRequest(payload=PAYLOAD), _user())
            assert exc.value.status_code == 403


@pytest.mark.asyncio
async def test_invalid_payload_and_error_report() -> None:
    async with serve() as url:
        with patch.object(api, "_get_server", AsyncMock(return_value=_server(url))):
            with pytest.raises(HTTPException) as exc:
                await api.post_action(
                    3, api.ActionRequest(payload={"name": ""}), _user()
                )
            assert exc.value.status_code == 422
            resp = await api.post_action(
                3,
                api.ActionRequest(
                    kind="error",
                    payload={"code": "RENDER", "message": "boom", "surfaceId": "dash"},
                ),
                _user(),
            )
    assert resp.messages == []


@pytest.mark.asyncio
async def test_server_without_a2ui_is_404() -> None:
    with (
        patch.object(
            api, "_get_server", AsyncMock(return_value=_server("http://127.0.0.1:9/m"))
        ),
        pytest.raises(HTTPException) as exc,
    ):
        await api.post_action(3, api.ActionRequest(payload=PAYLOAD), _user())
    assert exc.value.status_code == 404
