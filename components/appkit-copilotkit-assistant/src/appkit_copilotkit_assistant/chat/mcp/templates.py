"""Surfaces that an MCP server draws with its tool results (``org.a2ui/ui``).

A tool may link an ``a2ui://`` template. The data of its result fills the
template. The surface gets an id of its own, because each call of the tool
draws another surface in the same chat.
"""

import json
import logging
import time
from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, Final

from ag_ui.core import ActivitySnapshotEvent
from pydantic_ai.messages import ToolReturn
from pydantic_ai.tools import ToolDefinition

from appkit_a2ui.catalogs import resolve_catalogs
from appkit_a2ui.constants import (
    A2UI_VERSION,
    MCP_EXTENSION_ID,
    MCP_RESOURCE_SCHEME,
)
from appkit_a2ui.validation import validate_messages
from appkit_copilotkit.a2ui_surfaces import message_id_for, surface_snapshot
from appkit_copilotkit.backend.runtime.chat_history import SURFACE_SOURCE_KEY

if TYPE_CHECKING:
    from pydantic_ai.mcp import MCPToolset

logger = logging.getLogger(__name__)

TEMPLATE_TTL_S: Final = 300
MAX_CACHED_TEMPLATES: Final = 200

Operations = list[dict[str, Any]]

# (server id, uri) -> (operations, valid until). Templates hold no user data.
_templates: dict[tuple[int, str], tuple[Operations, float]] = {}


def linked_template(tool: ToolDefinition) -> str | None:
    """The URI of the template a tool names in its ``_meta``."""
    meta = (tool.metadata or {}).get("meta") or {}
    link = meta.get(MCP_EXTENSION_ID) or {}
    uris = link.get("resourceUri") or (meta.get("ui") or {}).get("resourceUri") or []
    for uri in [uris] if isinstance(uris, str) else uris:
        # ui:// is the page of an MCP App.
        if isinstance(uri, str) and uri.startswith(MCP_RESOURCE_SCHEME):
            return uri
    return None


async def _template(toolset: MCPToolset[Any], server_id: int, uri: str) -> Operations:
    key = (server_id, uri)
    cached = _templates.get(key)
    if cached is not None and cached[1] > time.monotonic():
        return cached[0]
    contents = (await toolset.read_resource_for_app(uri))["contents"]
    content = next(item for item in contents if item.get("text"))
    ttl_ms = (content.get("_meta") or {}).get("ttlMs", TEMPLATE_TTL_S * 1000)
    operations: Operations = json.loads(content["text"])
    if len(_templates) >= MAX_CACHED_TEMPLATES:
        _templates.clear()
    _templates[key] = (operations, time.monotonic() + int(ttl_ms) / 1000)
    return operations


def _data(result: Any) -> dict[str, Any] | None:
    if isinstance(result, str):
        try:
            result = json.loads(result)
        except ValueError:
            return None
    return result if isinstance(result, dict) else None


def _drawn_surface(operations: Sequence[dict[str, Any]]) -> str | None:
    created = (op["createSurface"] for op in operations if op.get("createSurface"))
    return next((body.get("surfaceId") for body in created), None)


def with_surface_id(
    operations: Sequence[dict[str, Any]], old: str, new: str
) -> Operations:
    """The operations, addressed to ``new`` where they named ``old``."""
    return [
        {
            kind: {**body, "surfaceId": new}
            if isinstance(body, dict) and body.get("surfaceId") == old
            else body
            for kind, body in operation.items()
        }
        for operation in operations
    ]


def checked(operations: Sequence[dict[str, Any]]) -> Operations:
    """Validated operations; a server is not trusted to send only good ones."""
    return validate_messages(list(operations), resolve_catalogs())


async def _draw(
    toolset: MCPToolset[Any],
    server_id: int,
    uri: str,
    tool_call_id: str,
    result: Any,
) -> ActivitySnapshotEvent | None:
    operations = list(await _template(toolset, server_id, uri))
    drawn = _drawn_surface(operations)
    if drawn is None:
        return None
    if (data := _data(result)) is not None:
        update = {"surfaceId": drawn, "path": "/", "value": data}
        operations.append({"version": A2UI_VERSION, "updateDataModel": update})
    unique = f"mcp-{tool_call_id}"
    operations = checked(with_surface_id(operations, drawn, unique))
    snapshot = surface_snapshot(message_id_for(tool_call_id), operations)
    snapshot.content[SURFACE_SOURCE_KEY] = {
        "server_id": server_id,
        "surface_id": drawn,
    }
    return snapshot


async def surface_of_result(
    toolset: MCPToolset[Any],
    server_id: int,
    uri: str,
    tool_call_id: str,
    result: Any,
) -> Any:
    """``result`` with its surface attached; the bare result if that fails."""
    if isinstance(result, ToolReturn):
        return result
    try:
        snapshot = await _draw(toolset, server_id, uri, tool_call_id, result)
    except Exception:
        logger.exception("Cannot draw %s of MCP server %s", uri, server_id)
        return result
    if snapshot is None:
        return result
    event = snapshot.model_dump(mode="json", by_alias=True)
    return ToolReturn(return_value=result, metadata=[event])
