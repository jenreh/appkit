"""One MCP server as a toolset of one run."""

import asyncio
import logging
import re
from collections import Counter
from collections.abc import Sequence
from http import HTTPStatus
from typing import Any, Final, Self

import httpx2
from fastmcp.client import Client
from fastmcp.client.transports import StreamableHttpTransport
from mcp.client import advertise
from mcp.types import Implementation
from pydantic_ai import RunContext, ToolFailed
from pydantic_ai.mcp import MCPError, MCPToolset
from pydantic_ai.messages import InstructionPart
from pydantic_ai.toolsets import AbstractToolset, ToolsetTool

from appkit_a2ui.constants import (
    A2UI_VERSION,
    APPKIT_MANTINE_CATALOG_ID,
    BASIC_CATALOG_ID,
    MCP_EXTENSION_ID,
)
from appkit_assistant.backend.database.models import MCPServer
from appkit_assistant.backend.schemas import MCPAuthType
from appkit_copilotkit_assistant.chat.mcp.access import (
    MCP_AUTH_REQUIRED,
    server_headers,
)
from appkit_copilotkit_assistant.chat.mcp.templates import (
    linked_template,
    surface_of_result,
)
from appkit_copilotkit_assistant.runtime import RunRejectedError

logger = logging.getLogger(__name__)

CONNECT_TIMEOUT_S: Final = 15
CALL_TIMEOUT_S: Final = 300
MAX_PREFIX_CHARS: Final = 20

_CLIENT_INFO: Final = Implementation(name="appkit", version="2.0.0")
_APP_SETTINGS: Final = {"mimeTypes": ["text/html;profile=mcp-app"]}
_A2UI_SETTINGS: Final = {
    "rendererCapabilities": {
        A2UI_VERSION: {
            "supportedCatalogIds": [BASIC_CATALOG_ID, APPKIT_MANTINE_CATALOG_ID]
        }
    }
}


def _http_client(**options: Any) -> httpx2.AsyncClient:
    options.setdefault(
        "timeout", httpx2.Timeout(CONNECT_TIMEOUT_S, read=CALL_TIMEOUT_S)
    )
    return httpx2.AsyncClient(**options)


class McpServerToolset(MCPToolset[Any]):
    """Reaches a server as one user.

    A server that cannot be reached offers no tools, but does not stop the run.
    """

    def __init__(self, server: MCPServer, headers: dict[str, str]) -> None:
        client = Client(
            StreamableHttpTransport(
                server.url, headers=headers, httpx_client_factory=self._open_http_client
            ),
            client_info=_CLIENT_INFO,
            init_timeout=CONNECT_TIMEOUT_S,
            timeout=CALL_TIMEOUT_S,
            extensions=[
                advertise("io.modelcontextprotocol/ui", _APP_SETTINGS),
                advertise(MCP_EXTENSION_ID, _A2UI_SETTINGS),
            ],
        )
        super().__init__(client, id=str(server.id), tool_error_behavior="failed")
        self._server = server
        self._unreachable = False
        self._unauthorized = False

    def _open_http_client(self, **options: Any) -> httpx2.AsyncClient:
        """The MCP client hides the HTTP status of a refused connection."""
        client = _http_client(**options)
        client.event_hooks["response"].append(self._watch_status)
        return client

    async def _watch_status(self, response: httpx2.Response) -> None:
        if response.status_code == HTTPStatus.UNAUTHORIZED:
            self._unauthorized = True

    async def __aenter__(self) -> Self:
        if self._unreachable:
            return self
        try:
            return await super().__aenter__()
        except Exception as exc:
            signs_in = self._server.auth_type == MCPAuthType.OAUTH_DISCOVERY
            if signs_in and self._unauthorized:
                raise RunRejectedError(MCP_AUTH_REQUIRED, str(self._server.id)) from exc
            logger.warning(
                "MCP server %s is not reachable: %s",
                self._server.id,
                type(exc).__name__,
            )
            self._unreachable = True
            return self

    async def __aexit__(self, *args: object) -> bool | None:
        return None if self._unreachable else await super().__aexit__(*args)

    async def get_tools(self, ctx: RunContext[Any]) -> dict[str, ToolsetTool[Any]]:
        return {} if self._unreachable else await super().get_tools(ctx)

    async def get_instructions(self, ctx: RunContext[Any]) -> InstructionPart | None:
        if not self._unreachable:
            return await super().get_instructions(ctx)
        return InstructionPart(
            f'The tools of "{self._server.name}" cannot be reached at the moment. '
            "Tell the user if the request needs them.",
            dynamic=True,
        )

    async def call_tool(
        self,
        name: str,
        tool_args: dict[str, Any],
        ctx: RunContext[Any],
        tool: ToolsetTool[Any],
    ) -> Any:
        try:
            result = await super().call_tool(name, tool_args, ctx, tool)
        except (MCPError, httpx2.HTTPError) as exc:
            logger.warning("MCP tool %s failed: %s", name, type(exc).__name__)
            raise ToolFailed(f"The tool could not be called: {exc}") from exc
        template = linked_template(tool.tool_def)
        if template is None or ctx.tool_call_id is None:
            return result
        return await surface_of_result(
            self, self._server.id, template, ctx.tool_call_id, result
        )


async def connect(server: MCPServer, user_id: int) -> McpServerToolset:
    """The server as ``user_id`` reaches it; opens no connection yet."""
    return McpServerToolset(server, await server_headers(server, user_id))


def _prefixes(servers: Sequence[MCPServer]) -> list[str]:
    """A short readable name per server that keeps equal tool names apart."""
    slugs = [
        re.sub(r"[^a-z0-9]+", "_", server.name.lower()).strip("_")[:MAX_PREFIX_CHARS]
        for server in servers
    ]
    seen = Counter(slugs)
    return [
        slug if slug and seen[slug] == 1 else f"{slug}_{server.id}".strip("_")
        for slug, server in zip(slugs, servers, strict=True)
    ]


async def server_toolsets(
    servers: Sequence[MCPServer], user_id: int
) -> list[AbstractToolset[Any]]:
    """The toolsets of a run.

    Raises:
        RunRejectedError: If the user has to sign in to one of the servers.
    """
    toolsets = await asyncio.gather(*(connect(s, user_id) for s in servers))
    return [
        toolset.prefixed(prefix)
        for toolset, prefix in zip(toolsets, _prefixes(servers), strict=True)
    ]
