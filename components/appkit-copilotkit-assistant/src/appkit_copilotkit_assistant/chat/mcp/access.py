"""Which MCP servers a user may reach, and as whom."""

import json
import logging
from collections.abc import Collection, Sequence
from functools import lru_cache
from typing import Final
from urllib.parse import urlsplit

from appkit_assistant.backend.database.models import MCPServer
from appkit_assistant.backend.database.repositories import mcp_server_repo
from appkit_assistant.backend.schemas import MCPAuthType
from appkit_assistant.backend.services.mcp_auth_service import (
    MCPAuthService,
    mcp_oauth_redirect_uri,
)
from appkit_assistant.backend.services.mcp_token_service import MCPTokenService
from appkit_auth.users import User
from appkit_commons.database.session import get_asyncdb_session, get_session_manager
from appkit_copilotkit_assistant.runtime import RunRejectedError

logger = logging.getLogger(__name__)

MCP_AUTH_REQUIRED: Final = "mcp_auth_required"
"""Code of a refused run; its message is the id of the server."""
USER_ID_HEADER: Final = "x-user-id"


@lru_cache(maxsize=1)
def _auth_service() -> MCPAuthService:
    return MCPAuthService(redirect_uri=mcp_oauth_redirect_uri())


async def available_servers(user: User) -> list[MCPServer]:
    """The active servers whose role the user has."""
    async with get_asyncdb_session() as session:
        servers = await mcp_server_repo.find_all_active_ordered_by_name(session)
        session.expunge_all()
    return [s for s in servers if not s.required_role or s.required_role in user.roles]


async def selected_servers(user: User, wanted: Collection[int]) -> list[MCPServer]:
    """The wanted servers, without those that are gone or not allowed."""
    if not wanted:
        return []
    return [server for server in await available_servers(user) if server.id in wanted]


def _configured_headers(server: MCPServer) -> dict[str, str]:
    try:
        headers = json.loads(server.headers or "{}")
    except json.JSONDecodeError:
        headers = None
    if not isinstance(headers, dict):
        logger.warning("Ignoring invalid headers of MCP server %s", server.id)
        return {}
    return {str(name): str(value) for name, value in headers.items()}


async def server_headers(server: MCPServer, user_id: int) -> dict[str, str]:
    """The headers of one user's requests to a server.

    Raises:
        RunRejectedError: If the user has to sign in to the server first.
    """
    headers = _configured_headers(server)
    # Our own headers win: an admin's typo must not hide who the user is.
    ours: dict[str, str] = {}
    if server.inject_user_id:
        ours[USER_ID_HEADER] = str(user_id)
    if server.auth_type == MCPAuthType.OAUTH_DISCOVERY:
        tokens = MCPTokenService(_auth_service())
        token = await tokens.get_valid_token(server, user_id)
        if token is None:
            raise RunRejectedError(MCP_AUTH_REQUIRED, str(server.id))
        ours["Authorization"] = f"Bearer {token.access_token}"
    replaced = {name.lower() for name in ours}
    kept = {k: v for k, v in headers.items() if k.lower() not in replaced}
    return kept | ours


async def sign_in_url(server: MCPServer, user_id: int) -> str:
    """Where the user signs in to the server; registers us there if needed."""
    with get_session_manager().session() as session:
        url, _ = await _auth_service().build_authorization_url_with_registration(
            server, session=session, user_id=user_id
        )
    # It comes from the server's own description of itself.
    if urlsplit(url).scheme not in {"http", "https"}:
        raise ValueError("The sign-in address is not a web address")
    return url


def server_prompts(servers: Sequence[MCPServer]) -> str:
    """The admin's hints when to use which server."""
    return "\n".join(f"- {server.prompt}" for server in servers if server.prompt)
