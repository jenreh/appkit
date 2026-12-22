"""Requests of MCP App pages, relayed to their server as the signed-in user."""

import logging
from typing import Any, Final

from pydantic_ai.mcp import MCPError

from appkit_auth.users import User
from appkit_copilotkit_assistant.chat.mcp.access import selected_servers
from appkit_copilotkit_assistant.chat.mcp.toolset import connect
from appkit_copilotkit_assistant.runtime import McpAppRequest, RunRejectedError

logger = logging.getLogger(__name__)

APP_RESOURCE_SCHEME: Final = "ui://"


def _refused(code: str) -> RunRejectedError:
    return RunRejectedError(code, "The request of the app page was refused")


async def answer_app_page(user: User, request: McpAppRequest) -> dict[str, Any]:
    """Read a page or call an app tool.

    Raises:
        RunRejectedError: If the user may not use the server, or the server
            refuses the request.
    """
    server_id = int(request.server_id) if request.server_id.isdecimal() else 0
    servers = await selected_servers(user, [server_id])
    if not servers:
        raise _refused("mcp_server_unavailable")
    toolset = await connect(servers[0], user.user_id)
    params = request.params
    logger.debug("MCP App request %s: server=%s", request.method, server_id)
    try:
        if request.method == "tools/call":
            return await toolset.call_tool_for_app(
                str(params.get("name")), params.get("arguments")
            )
        uri = str(params.get("uri"))
        if not uri.startswith(APP_RESOURCE_SCHEME):
            raise _refused("mcp_request_invalid")
        return await toolset.read_resource_for_app(uri)
    except MCPError as exc:
        logger.info("MCP App request refused: server=%s code=%s", server_id, exc.code)
        raise _refused("mcp_request_failed") from exc
