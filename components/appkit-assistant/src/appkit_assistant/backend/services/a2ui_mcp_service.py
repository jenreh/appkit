"""A2UI MCP extension (``org.a2ui/ui``, 2025-11-25 binding) client service.

The assistant talks to MCP servers through the LLM provider, so it only sees
the text of a tool result. This service runs a parallel direct MCP connection
that advertises the ``org.a2ui/ui`` extension, discovers tools that link an
``a2ui://`` template, fetches that template and binds the tool result to it,
and forwards user actions to the reserved app-only ``a2ui_action`` tool.

Not implemented: the MCP 2026-07-28 negotiation (capabilities per request
instead of on ``initialize``); it would replace ``_A2UI_EXTENSIONS`` here.
"""

import json
import logging
import time
from typing import Any

from mcp.types import CallToolResult, EmbeddedResource, Tool

from appkit_a2ui.actions import A2uiAction, A2uiRendererError
from appkit_a2ui.catalogs import resolve_catalogs
from appkit_a2ui.constants import (
    A2UI_MIME_TYPE,
    A2UI_VERSION,
    APPKIT_MANTINE_CATALOG_ID,
    BASIC_CATALOG_ID,
    MCP_ACTION_TOOL,
    MCP_ERROR_TOOL,
    MCP_EXTENSION_ID,
    MCP_RESOURCE_SCHEME,
)
from appkit_a2ui.validation import validate_messages
from appkit_assistant.backend.database.models import MCPServer
from appkit_assistant.backend.schemas import A2uiToolInfo, A2uiViewData
from appkit_assistant.backend.services.mcp_apps_service import McpAppsService

logger = logging.getLogger(__name__)

_CACHE_TTL_S = 300
_DEFAULT_TEMPLATE_TTL_MS = 300_000
_A2UI_EXTENSIONS: dict[str, Any] = {
    MCP_EXTENSION_ID: {
        "rendererCapabilities": {
            A2UI_VERSION: {
                "supportedCatalogIds": [BASIC_CATALOG_ID, APPKIT_MANTINE_CATALOG_ID]
            }
        }
    }
}

Messages = list[dict[str, Any]]


class A2uiMcpService(McpAppsService):
    """Discovers A2UI tools, binds their results and relays actions."""

    _a2ui_tool_cache: dict[tuple[int, int], tuple[list[A2uiToolInfo], float]] = {}
    # (server_id, uri) -> (messages, expires_at monotonic)
    _template_cache: dict[tuple[int, str], tuple[Messages, float]] = {}

    def _connect_for_a2ui(self, server: MCPServer, user_id: int):
        return self._connect_for_apps(server, user_id, extensions=_A2UI_EXTENSIONS)

    # -- discovery --------------------------------------------------------

    async def discover_a2ui_tools(
        self, server: MCPServer, user_id: int
    ) -> list[A2uiToolInfo]:
        """List tools on ``server`` that link an A2UI template."""
        if server.id is None:
            return []
        key = (server.id, user_id)
        if (cached := self._a2ui_tool_cache.get(key)) and (
            time.monotonic() - cached[1] < _CACHE_TTL_S
        ):
            return cached[0]
        try:
            async with self._connect_for_a2ui(server, user_id) as session:
                result = await session.list_tools()
        except Exception:
            logger.exception("A2UI tool discovery failed on server %s", server.name)
            return []
        tools = [i for t in result.tools if (i := _tool_info(t, server))]
        self._a2ui_tool_cache[key] = (tools, time.monotonic())
        logger.debug("Discovered %d A2UI tools on %s", len(tools), server.name)
        return tools

    # -- view building ----------------------------------------------------

    async def build_view(
        self,
        server: MCPServer,
        user_id: int,
        tool: A2uiToolInfo,
        result_text: str,
    ) -> A2uiViewData | None:
        """Bind a tool result (JSON text) to its template; None if unusable."""
        try:
            template = await self._load_template(server, user_id, tool)
            if not template:
                return None
            messages = _bind_data(template, tool.surface_id, _parse_data(result_text))
            messages = validate_messages(messages, resolve_catalogs())
            surface_id = _surface_id(messages) or tool.surface_id
            if not surface_id:
                return None
        except Exception:
            logger.exception("Failed to build A2UI view for tool %s", tool.tool_name)
            return None
        return A2uiViewData(
            server_id=server.id or 0,
            server_name=server.name,
            tool_name=tool.tool_name,
            surface_id=surface_id,
            messages_json=json.dumps(messages),
        )

    async def _load_template(
        self, server: MCPServer, user_id: int, tool: A2uiToolInfo
    ) -> Messages | None:
        for uri in tool.resource_uris:
            key = (server.id or 0, uri)
            cached = self._template_cache.get(key)
            if cached and cached[1] > time.monotonic():
                return cached[0]
            async with self._connect_for_a2ui(server, user_id) as session:
                result = await session.read_resource(uri)
            for content in result.contents:
                text = getattr(content, "text", None)
                if not text or getattr(content, "mime_type", A2UI_MIME_TYPE) not in (
                    A2UI_MIME_TYPE,
                    None,
                ):
                    continue
                messages = json.loads(text)
                meta = getattr(content, "meta", None) or {}
                ttl_ms = int(meta.get("ttlMs", _DEFAULT_TEMPLATE_TTL_MS))
                self._template_cache[key] = (
                    messages,
                    time.monotonic() + ttl_ms / 1000,
                )
                return messages
        return None

    # -- actions ----------------------------------------------------------

    async def call_action(
        self, server: MCPServer, user_id: int, action: A2uiAction
    ) -> Messages:
        """Send a user action to the server; return the A2UI messages it replies."""
        async with self._connect_for_a2ui(server, user_id) as session:
            result = await session.call_tool(MCP_ACTION_TOOL, action.wire())
        return _result_messages(result)

    async def report_error(
        self, server: MCPServer, user_id: int, error: A2uiRendererError
    ) -> None:
        """Forward a renderer error to the server's ``a2ui_error`` tool."""
        try:
            async with self._connect_for_a2ui(server, user_id) as session:
                await session.call_tool(
                    MCP_ERROR_TOOL, error.model_dump(exclude_none=True)
                )
        except Exception:
            logger.debug("a2ui_error not delivered to %s", server.name, exc_info=True)


def _tool_info(tool: Tool, server: MCPServer) -> A2uiToolInfo | None:
    meta = getattr(tool, "meta", None) or {}
    ext = meta.get(MCP_EXTENSION_ID) or {}
    uris = ext.get("resourceUri") or (meta.get("ui") or {}).get("resourceUri") or []
    uris = [uris] if isinstance(uris, str) else list(uris)
    # ui:// is an MCP App (HTML); only a2ui:// templates are ours.
    uris = [u for u in uris if isinstance(u, str) and u.startswith(MCP_RESOURCE_SCHEME)]
    if not uris:
        return None
    return A2uiToolInfo(
        tool_name=tool.name,
        resource_uris=uris,
        surface_id=ext.get("structuredContentSurfaceId"),
        server_id=server.id or 0,
        server_label=server.name,
    )


def _parse_data(text: str) -> dict[str, Any] | None:
    try:
        data = json.loads(text)
    except (TypeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _surface_id(messages: Messages) -> str | None:
    for msg in messages:
        if body := msg.get("createSurface"):
            return body.get("surfaceId")
    return None


def _bind_data(
    template: Messages, surface_id: str | None, data: dict[str, Any] | None
) -> Messages:
    """Append a root ``updateDataModel`` carrying the structured content."""
    messages = list(template)
    target = surface_id or _surface_id(messages)
    if data is None or not target:
        return messages
    messages.append(
        {
            "version": A2UI_VERSION,
            "updateDataModel": {"surfaceId": target, "path": "/", "value": data},
        }
    )
    return messages


def _result_messages(result: CallToolResult) -> Messages:
    """Extract A2UI messages from embedded resources and ``_meta.messages``."""
    out: Messages = []
    for item in result.content:
        if isinstance(item, EmbeddedResource):
            res = item.resource
            if getattr(res, "mime_type", None) == A2UI_MIME_TYPE and hasattr(
                res, "text"
            ):
                out.extend(json.loads(res.text))
    meta = getattr(result, "meta", None) or {}
    out.extend((meta.get(MCP_EXTENSION_ID) or {}).get("messages") or [])
    return out
