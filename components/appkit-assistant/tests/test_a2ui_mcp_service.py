"""A2uiMcpService against a real in-process FastMCP 4 server over HTTP."""

import json
from unittest.mock import MagicMock

import pytest

from appkit_a2ui.actions import A2uiAction
from appkit_assistant.backend.schemas import MCPAuthType
from appkit_assistant.backend.services.a2ui_mcp_service import A2uiMcpService

from .test_a2ui_fixture_server import ACTIONS, serve


@pytest.fixture(autouse=True)
def _clear() -> None:
    A2uiMcpService._a2ui_tool_cache.clear()
    A2uiMcpService._template_cache.clear()
    ACTIONS.clear()


def _server(url: str) -> MagicMock:
    s = MagicMock()
    s.id = 7
    s.name = "Fixture"
    s.url = url
    s.auth_type = MCPAuthType.NONE
    s.headers = "{}"
    return s


@pytest.mark.asyncio
async def test_discover_view_and_action_round_trip() -> None:
    async with serve() as url:
        server, svc = _server(url), A2uiMcpService()

        tools = await svc.discover_a2ui_tools(server, 1)
        assert [t.tool_name for t in tools] == ["dashboard"]
        assert tools[0].resource_uris == ["a2ui://dash"]
        assert tools[0].surface_id == "dash"

        view = await svc.build_view(server, 1, tools[0], json.dumps({"title": "Q3"}))
        assert view is not None
        assert view.surface_id == "dash"
        messages = json.loads(view.messages_json)
        assert messages[-1]["updateDataModel"]["value"] == {"title": "Q3"}
        assert "updateComponents" in messages[1]

        action = A2uiAction(
            name="refresh",
            surfaceId="dash",
            sourceComponentId="b",
            timestamp="2026-01-01T00:00:00Z",
            context={},
        )
        reply = await svc.call_action(server, 1, action)
        assert reply[0]["updateDataModel"]["value"] == "Refreshed"
        assert ACTIONS[0].name == "refresh"


@pytest.mark.asyncio
async def test_template_is_cached_and_plain_text_binds_nothing() -> None:
    async with serve() as url:
        server, svc = _server(url), A2uiMcpService()
        tool = (await svc.discover_a2ui_tools(server, 1))[0]
        view = await svc.build_view(server, 1, tool, "not json")
        assert view is not None
        assert "updateDataModel" not in view.messages_json
        assert (7, "a2ui://dash") in svc._template_cache


@pytest.mark.asyncio
async def test_unreachable_server_degrades_quietly() -> None:
    svc = A2uiMcpService()
    assert await svc.discover_a2ui_tools(_server("http://127.0.0.1:9/mcp"), 1) == []
