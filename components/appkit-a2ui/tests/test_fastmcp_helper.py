"""FastMCP >= 4 helper: meta, resource MIME type, ToolResult shape, gating."""

import json

import pytest
from fastmcp import Client, FastMCP
from mcp.client.extension import advertise

from appkit_a2ui.constants import (
    A2UI_MIME_TYPE,
    APPKIT_MANTINE_CATALOG_ID,
    MCP_ACTION_TOOL,
    MCP_ERROR_TOOL,
    MCP_EXTENSION_ID,
)
from appkit_a2ui.fastmcp import a2ui_template, a2ui_tool, register_a2ui_actions

TEMPLATE = [
    {
        "version": "1.0",
        "createSurface": {"surfaceId": "dash", "catalogId": APPKIT_MANTINE_CATALOG_ID},
    },
    {
        "version": "1.0",
        "updateComponents": {
            "surfaceId": "dash",
            "components": [
                {"id": "root", "component": "Stack", "children": ["t"]},
                {"id": "t", "component": "Title", "text": {"@path": "/title"}},
            ],
        },
    },
]


def build_server() -> FastMCP:
    mcp = FastMCP("a2ui-test")
    a2ui_template(mcp, "a2ui://dash", TEMPLATE, description="Dash")

    @a2ui_tool(mcp, resource_uri="a2ui://dash", surface_id="dash", name="dashboard")
    def dashboard(title: str = "Hello") -> dict:
        """Show a dashboard."""
        return {"title": title}

    async def on_action(action):
        if action.name == "rename":
            return [
                {
                    "version": "1.0",
                    "updateDataModel": {
                        "surfaceId": action.surface_id,
                        "path": "/title",
                        "value": "Renamed",
                    },
                }
            ]
        return None

    register_a2ui_actions(mcp, on_action)
    return mcp


def a2ui_client(mcp: FastMCP) -> Client:
    return Client(mcp, extensions=[advertise(MCP_EXTENSION_ID, {})])


async def test_template_resource_is_a2ui_json() -> None:
    async with Client(build_server()) as client:
        resources = await client.list_resources()
        assert [str(r.uri) for r in resources] == ["a2ui://dash"]
        assert resources[0].mimeType == A2UI_MIME_TYPE
        contents = await client.read_resource("a2ui://dash")
        assert contents[0].mimeType == A2UI_MIME_TYPE
        assert json.loads(contents[0].text) == TEMPLATE


async def test_tool_descriptor_meta() -> None:
    async with Client(build_server()) as client:
        tools = {t.name: t for t in await client.list_tools()}
    meta = tools["dashboard"].meta[MCP_EXTENSION_ID]
    assert meta["resourceUri"] == "a2ui://dash"
    assert meta["mimeType"] == A2UI_MIME_TYPE
    assert meta["structuredContentSurfaceId"] == "dash"
    assert meta["visibility"] == ["model", "app"]
    for reserved in (MCP_ACTION_TOOL, MCP_ERROR_TOOL):
        assert tools[reserved].meta[MCP_EXTENSION_ID]["visibility"] == ["app"]
        assert tools[reserved].meta["ui"]["visibility"] == ["app"]


async def test_text_only_without_capability() -> None:
    async with Client(build_server()) as client:
        result = await client.call_tool("dashboard", {"title": "Hi"})
    assert result.structured_content == {"title": "Hi"}
    assert json.loads(result.content[0].text) == {"title": "Hi"}
    assert result.meta[MCP_EXTENSION_ID] == {"resourceUri": []}


async def test_action_requires_capability() -> None:
    async with Client(build_server()) as client:
        with pytest.raises(Exception, match=r"org\.a2ui/ui"):
            await client.call_tool(
                MCP_ACTION_TOOL,
                {
                    "name": "x",
                    "surfaceId": "dash",
                    "sourceComponentId": "b",
                    "timestamp": "t",
                    "context": {},
                },
            )


async def test_surface_linkage_with_capability() -> None:
    async with a2ui_client(build_server()) as client:
        result = await client.call_tool("dashboard", {"title": "Hi"})
    assert result.structured_content == {"title": "Hi"}
    body = result.meta[MCP_EXTENSION_ID]
    assert body["resourceUri"] == "a2ui://dash"
    assert body["structuredContentSurfaceId"] == "dash"
    assert body["mimeType"] == A2UI_MIME_TYPE


async def test_action_round_trip_returns_embedded_messages() -> None:
    async with a2ui_client(build_server()) as client:
        result = await client.call_tool(
            MCP_ACTION_TOOL,
            {
                "name": "rename",
                "surfaceId": "dash",
                "sourceComponentId": "b",
                "timestamp": "2026-12-12T00:00:00Z",
                "context": {},
            },
        )
        plain = await client.call_tool(
            MCP_ACTION_TOOL,
            {
                "name": "other",
                "surfaceId": "dash",
                "sourceComponentId": "b",
                "timestamp": "t",
                "context": {},
            },
        )
    embedded = [c for c in result.content if getattr(c, "type", "") == "resource"]
    assert embedded[0].resource.mimeType == A2UI_MIME_TYPE
    ops = json.loads(embedded[0].resource.text)
    assert ops[0]["updateDataModel"]["value"] == "Renamed"
    assert all(getattr(c, "type", "") == "text" for c in plain.content)


async def test_error_tool_logs_and_replies() -> None:
    mcp = build_server()
    async with a2ui_client(mcp) as client:
        result = await client.call_tool(
            MCP_ERROR_TOOL,
            {"code": "VALIDATION_FAILED", "message": "bad", "surfaceId": "dash"},
        )
    assert result.content[0].text == "Error recorded."


def test_template_rejects_bad_uri_and_invalid_messages() -> None:
    mcp = FastMCP("x")
    with pytest.raises(ValueError, match="a2ui://"):
        a2ui_template(mcp, "http://x", TEMPLATE)
    bad = [
        TEMPLATE[0],
        {
            "version": "1.0",
            "updateComponents": {
                "surfaceId": "dash",
                "components": [{"id": "root", "component": "Nope"}],
            },
        },
    ]
    with pytest.raises(ValueError, match="Nope"):
        a2ui_template(mcp, "a2ui://bad", bad)
