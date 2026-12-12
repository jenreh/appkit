# ruff: noqa: N803  (tool argument names are the camelCase A2UI wire names)
"""FastMCP >= 4 helper for the A2UI MCP extension (``org.a2ui/ui``).

Requires the ``fastmcp`` extra. Three building blocks::

    a2ui_template(mcp, "a2ui://dash", messages)  # layout resource


    @a2ui_tool(mcp, resource_uri="a2ui://dash", surface_id="dash")
    def dashboard() -> dict: ...  # data -> surface


    register_a2ui_actions(mcp, on_action)  # a2ui_action/a2ui_error

Everything is gated on the client capability: without ``org.a2ui/ui`` the tools
return plain text and ``structuredContent`` only.
"""

import functools
import inspect
import json
import logging
from collections.abc import Awaitable, Callable, Sequence
from typing import Any

try:
    from fastmcp import Context, FastMCP
    from fastmcp.exceptions import ToolError
    from fastmcp.resources import ResourceContent, ResourceResult
    from fastmcp.server.dependencies import get_context
    from fastmcp.tools import ToolResult
except ImportError as exc:  # pragma: no cover - exercised only without the extra
    msg = "appkit_a2ui.fastmcp needs the 'fastmcp' extra: appkit-a2ui[fastmcp]"
    raise ImportError(msg) from exc

from mcp.types import EmbeddedResource, TextContent, TextResourceContents

from appkit_a2ui.actions import A2uiAction, A2uiRendererError
from appkit_a2ui.catalogs import resolve_catalogs
from appkit_a2ui.constants import (
    A2UI_MIME_TYPE,
    MCP_ACTION_TOOL,
    MCP_ERROR_TOOL,
    MCP_EXTENSION_ID,
    MCP_RESOURCE_SCHEME,
)
from appkit_a2ui.validation import validate_messages

logger = logging.getLogger(__name__)

ActionResult = Sequence[dict[str, Any]] | dict[str, Any] | None
ActionHandler = Callable[[A2uiAction], ActionResult | Awaitable[ActionResult]]
ErrorHandler = Callable[[A2uiRendererError], ActionResult | Awaitable[ActionResult]]
_APP_ONLY = ["app"]


def _check_uri(uri: str) -> None:
    if not uri.startswith(MCP_RESOURCE_SCHEME):
        msg = f"A2UI resource URIs must use the a2ui:// scheme, got '{uri}'."
        raise ValueError(msg)


def _validated(messages: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Validate outgoing messages against the bundled catalogs."""
    return validate_messages(list(messages), resolve_catalogs())


def a2ui_template(
    mcp: FastMCP,
    uri: str,
    messages: Sequence[dict[str, Any]],
    *,
    name: str | None = None,
    description: str | None = None,
    ttl_ms: int = 300_000,
) -> None:
    """Register an ``a2ui://`` layout template as a resource."""
    _check_uri(uri)
    ops = _validated(messages)
    payload = json.dumps(ops)
    content_meta = {"ttlMs": ttl_ms, "cacheScope": "public"}

    @mcp.resource(
        uri,
        name=name or uri.removeprefix(MCP_RESOURCE_SCHEME).replace("/", "_"),
        description=description,
        mime_type=A2UI_MIME_TYPE,
    )
    def _template() -> ResourceResult:
        return ResourceResult(
            contents=[
                ResourceContent(payload, mime_type=A2UI_MIME_TYPE, meta=content_meta)
            ]
        )


def client_supports_a2ui() -> bool:
    """Whether the current MCP client advertised ``org.a2ui/ui``."""
    try:
        return get_context().client_supports_extension(MCP_EXTENSION_ID)
    except RuntimeError:
        return False


def a2ui_tool(
    mcp: FastMCP,
    *,
    resource_uri: str | None = None,
    messages: Sequence[dict[str, Any]] | None = None,
    surface_id: str | None = None,
    visibility: Sequence[str] = ("model", "app"),
    text: Callable[[Any], str] | str | None = None,
    **tool_kwargs: Any,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """Decorator: a tool whose returned data hydrates an A2UI surface.

    The decorated function returns the data (dict / model / list). The tool
    result carries it as ``structuredContent`` plus a text fallback, and links
    the template via ``_meta["org.a2ui/ui"]``. ``messages`` may carry a
    self-contained surface instead of a template ``resource_uri``.
    """
    if resource_uri:
        _check_uri(resource_uri)
    ui_messages = _validated(messages) if messages else None
    descriptor: dict[str, Any] = {
        "mimeType": A2UI_MIME_TYPE,
        "visibility": list(visibility),
    }
    if resource_uri:
        descriptor["resourceUri"] = resource_uri
    if surface_id:
        descriptor["structuredContentSurfaceId"] = surface_id
    meta = {**tool_kwargs.pop("meta", {}), MCP_EXTENSION_ID: descriptor}

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(fn)
        async def wrapper(*args: Any, **kwargs: Any) -> ToolResult:
            result = fn(*args, **kwargs)
            data = await result if inspect.isawaitable(result) else result
            return _tool_result(data, ui_messages, resource_uri, surface_id, text)

        mcp.tool(meta=meta, **tool_kwargs)(wrapper)
        return fn

    return decorator


def _tool_result(
    data: Any,
    ui_messages: list[dict[str, Any]] | None,
    resource_uri: str | None,
    surface_id: str | None,
    text: Callable[[Any], str] | str | None,
) -> ToolResult:
    structured = _structured(data)
    summary = text(data) if callable(text) else text
    summary = summary or json.dumps(structured, default=str)
    result_meta: dict[str, Any]
    if client_supports_a2ui():
        body: dict[str, Any] = {"mimeType": A2UI_MIME_TYPE}
        if resource_uri:
            body["resourceUri"] = resource_uri
        if surface_id:
            body["structuredContentSurfaceId"] = surface_id
        if ui_messages:
            body["messages"] = ui_messages
        result_meta = {MCP_EXTENSION_ID: body}
    else:
        result_meta = {MCP_EXTENSION_ID: {"resourceUri": []}}
    return ToolResult(
        content=[TextContent(type="text", text=summary)],
        structured_content=structured,
        meta=result_meta,
    )


def _structured(data: Any) -> dict[str, Any]:
    if hasattr(data, "model_dump"):
        data = data.model_dump(mode="json")
    return data if isinstance(data, dict) else {"result": data}


def register_a2ui_actions(
    mcp: FastMCP,
    on_action: ActionHandler,
    on_error: ErrorHandler | None = None,
) -> None:
    """Register the reserved app-only ``a2ui_action`` / ``a2ui_error`` tools.

    ``on_action`` may return A2UI messages (e.g. ``updateDataModel``), which are
    sent back as an embedded ``application/a2ui+json`` resource.
    """
    meta = {
        MCP_EXTENSION_ID: {"visibility": _APP_ONLY},
        "ui": {"visibility": _APP_ONLY},
    }

    @mcp.tool(name=MCP_ACTION_TOOL, meta=meta, description="Handle an A2UI action.")
    async def a2ui_action(  # noqa: N803
        name: str,
        surfaceId: str,
        sourceComponentId: str,
        timestamp: str,
        context: dict[str, Any],
        ctx: Context,
        userMessage: str | None = None,
        metadata: dict[str, Any] | None = None,  # noqa: ARG001
    ) -> ToolResult:
        _require_capability(ctx)
        action = A2uiAction.model_validate(
            {
                "name": name,
                "surfaceId": surfaceId,
                "sourceComponentId": sourceComponentId,
                "timestamp": timestamp,
                "context": context,
                "userMessage": userMessage,
            }
        )
        return _action_result(await _call(on_action, action), f"Handled {name}.")

    @mcp.tool(name=MCP_ERROR_TOOL, meta=meta, description="Receive an A2UI error.")
    async def a2ui_error(  # noqa: N803
        code: str,
        message: str,
        ctx: Context,
        surfaceId: str | None = None,
        functionCallId: str | None = None,
    ) -> ToolResult:
        _require_capability(ctx)
        error = A2uiRendererError.model_validate(
            {
                "code": code,
                "message": message,
                "surfaceId": surfaceId,
                "functionCallId": functionCallId,
            }
        )
        logger.warning("A2UI renderer error %s: %s", error.code, error.message)
        reply = await _call(on_error, error) if on_error else None
        return _action_result(reply, "Error recorded.")


def _require_capability(ctx: Context) -> None:
    if not ctx.client_supports_extension(MCP_EXTENSION_ID):
        msg = f"Client must advertise the '{MCP_EXTENSION_ID}' extension."
        raise ToolError(msg)


async def _call(handler: Callable[[Any], Any], arg: Any) -> ActionResult:
    result = handler(arg)
    return await result if inspect.isawaitable(result) else result


def _action_result(reply: ActionResult, summary: str) -> ToolResult:
    content: list[Any] = [TextContent(type="text", text=summary)]
    if reply:
        messages = [reply] if isinstance(reply, dict) else list(reply)
        content.append(
            EmbeddedResource(
                type="resource",
                resource=TextResourceContents(
                    uri="a2ui://action-result",
                    mime_type=A2UI_MIME_TYPE,
                    text=json.dumps(_validated(messages)),
                ),
            )
        )
    return ToolResult(content=content)
