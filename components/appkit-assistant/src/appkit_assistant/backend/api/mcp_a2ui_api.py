"""FastAPI endpoint relaying A2UI user actions to MCP servers.

``POST /api/mcp-a2ui/{server_id}/action`` is called by the ``a2ui_view``
component. The user identity comes from the session cookie; the caller must
hold the server's required role and the server must expose A2UI tools. The
server's reply (A2UI messages) is returned for the renderer to apply.
"""

import logging
from typing import Any, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ValidationError

from appkit_a2ui.actions import A2uiAction, A2uiRendererError
from appkit_a2ui.catalogs import resolve_catalogs
from appkit_a2ui.validation import A2uiSpecError, validate_messages
from appkit_assistant.backend.api.mcp_apps_api import _get_server
from appkit_assistant.backend.database.models import MCPServer
from appkit_assistant.backend.services.a2ui_mcp_service import A2uiMcpService
from appkit_assistant.backend.services.mcp_auth_service import MCPAuthService
from appkit_assistant.backend.services.mcp_token_service import MCPTokenService
from appkit_user.authentication.backend.models import User
from appkit_user.authentication.http_guard import RequiredSession

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/mcp-a2ui", tags=["mcp-a2ui"])

_service: A2uiMcpService | None = None


def _get_service() -> A2uiMcpService:
    global _service  # noqa: PLW0603
    if _service is None:
        auth = MCPAuthService(redirect_uri="")
        _service = A2uiMcpService(token_service=MCPTokenService(mcp_auth_service=auth))
    return _service


class ActionRequest(BaseModel):
    """Body: a renderer ``action`` or ``error`` message."""

    kind: Literal["action", "error"] = "action"
    payload: dict[str, Any]


class ActionResponse(BaseModel):
    """A2UI messages the server returned for the surface."""

    messages: list[dict[str, Any]] = []


async def _authorized_server(server_id: int, user: User) -> MCPServer:
    server = await _get_server(server_id)
    if not server.active or (
        server.required_role and server.required_role not in user.roles
    ):
        raise HTTPException(status_code=403, detail="Access to MCP server denied")
    if not await _get_service().discover_a2ui_tools(server, user.user_id):
        raise HTTPException(status_code=404, detail="Server has no A2UI support")
    return server


@router.post("/{server_id}/action")
async def post_action(
    server_id: int,
    request: ActionRequest,
    user: RequiredSession,
) -> ActionResponse:
    """Forward an action (or renderer error) to the owning MCP server."""
    server = await _authorized_server(server_id, user)
    service = _get_service()
    try:
        if request.kind == "error":
            error = A2uiRendererError.model_validate(request.payload)
            await service.report_error(server, user.user_id, error)
            return ActionResponse()
        action = A2uiAction.model_validate(request.payload)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail="Invalid A2UI message") from exc

    logger.debug("A2UI action %s on server %d", action.name, server_id)
    try:
        messages = await service.call_action(server, user.user_id, action)
        messages = validate_messages(messages, resolve_catalogs()) if messages else []
    except A2uiSpecError as exc:
        logger.warning("Rejected invalid A2UI reply from server %d: %s", server_id, exc)
        raise HTTPException(status_code=502, detail="Invalid A2UI reply") from exc
    except Exception as exc:
        logger.exception("A2UI action failed on server %d", server_id)
        raise HTTPException(status_code=502, detail="MCP action failed") from exc
    return ActionResponse(messages=messages)
