"""In-process FastMCP 4 server with A2UI tools, served over real HTTP."""

import asyncio
import socket
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import uvicorn
from fastmcp import FastMCP

from appkit_a2ui.actions import A2uiAction
from appkit_a2ui.constants import APPKIT_MANTINE_CATALOG_ID
from appkit_a2ui.fastmcp import a2ui_template, a2ui_tool, register_a2ui_actions

DASH_TEMPLATE: list[dict[str, Any]] = [
    {
        "version": "1.0",
        "createSurface": {
            "surfaceId": "dash",
            "catalogId": APPKIT_MANTINE_CATALOG_ID,
        },
    },
    {
        "version": "1.0",
        "updateComponents": {
            "surfaceId": "dash",
            "components": [
                {"id": "root", "component": "Stack", "children": ["t", "b"]},
                {"id": "t", "component": "Title", "text": {"@path": "/title"}},
                {
                    "id": "b",
                    "component": "Button",
                    "label": "Refresh",
                    "action": {"event": {"name": "refresh", "context": {}}},
                },
            ],
        },
    },
]

ACTIONS: list[A2uiAction] = []


def build_server() -> FastMCP:
    mcp = FastMCP("a2ui-fixture")
    a2ui_template(mcp, "a2ui://dash", DASH_TEMPLATE, description="Dashboard")

    @a2ui_tool(mcp, resource_uri="a2ui://dash", surface_id="dash", name="dashboard")
    def dashboard(title: str = "Sales") -> dict:
        """Show a dashboard."""
        return {"title": title}

    @mcp.tool(name="plain")
    def plain() -> str:
        """No UI."""
        return "hi"

    def on_action(action: A2uiAction) -> list[dict[str, Any]]:
        ACTIONS.append(action)
        return [
            {
                "version": "1.0",
                "updateDataModel": {
                    "surfaceId": action.surface_id,
                    "path": "/title",
                    "value": "Refreshed",
                },
            }
        ]

    register_a2ui_actions(mcp, on_action)
    return mcp


@asynccontextmanager
async def serve() -> AsyncIterator[str]:
    """Run the fixture server on a free port; yield its MCP URL."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    app = build_server().http_app()
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    )
    task = asyncio.create_task(server.serve())
    while not server.started:  # noqa: ASYNC110
        await asyncio.sleep(0.02)
    try:
        yield f"http://127.0.0.1:{port}/mcp"
    finally:
        server.should_exit = True
        await task
