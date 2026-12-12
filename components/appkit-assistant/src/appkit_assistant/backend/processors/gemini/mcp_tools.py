"""MCP session handling and tool conversion for the Gemini processor.

MCP stays client-side: OAuth tokens and ``x-user-id`` never leave our server.
"""

import copy
import logging
from collections.abc import AsyncGenerator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, field
from typing import Any, Final, NamedTuple

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from appkit_assistant.backend.database.models import MCPServer
from appkit_assistant.backend.schemas import MCPAuthType

logger = logging.getLogger(__name__)

# Maximum characters to show in tool result preview
TOOL_RESULT_PREVIEW_LENGTH: Final[int] = 500

GEMINI_FORBIDDEN_SCHEMA_FIELDS: Final[set[str]] = {
    "$schema",
    "$id",
    "$ref",
    "$defs",
    "definitions",
    "$comment",
    "examples",
    "default",
    "const",
    "contentMediaType",
    "contentEncoding",
    "additionalProperties",
    "additional_properties",
    "patternProperties",
    "unevaluatedProperties",
    "unevaluatedItems",
    "minItems",
    "maxItems",
    "minLength",
    "maxLength",
    "minimum",
    "maximum",
    "exclusiveMinimum",
    "exclusiveMaximum",
    "multipleOf",
    "pattern",
    "format",
    "title",
    "allOf",
    "oneOf",
    "not",
    "if",
    "then",
    "else",
    "dependentSchemas",
    "dependentRequired",
}


@dataclass
class MCPToolContext:
    """Context for MCP tool execution."""

    session: ClientSession
    server_name: str
    tools: dict[str, Any] = field(default_factory=dict)


class MCPSessionWrapper(NamedTuple):
    """Wrapper to store MCP connection details before creating actual session."""

    url: str
    headers: dict[str, str]
    name: str


class GeminiMCPMixin:
    """Client-side MCP support for the Gemini processor.

    Expects ``parse_mcp_headers``, ``get_valid_token`` and ``current_user_id``
    from ``MCPCapabilities``.
    """

    async def _create_mcp_sessions(
        self, servers: list[MCPServer], user_id: int | None
    ) -> tuple[list[MCPSessionWrapper], list[MCPServer]]:
        """Create MCP ClientSession objects for each server.

        Returns:
            Tuple with (sessions, auth_required_servers)
        """
        sessions = []
        auth_required = []

        for server in servers:
            try:
                # Parse headers using MCPCapabilities
                headers = self.parse_mcp_headers(server)

                # Handle OAuth - inject token
                if (
                    server.auth_type == MCPAuthType.OAUTH_DISCOVERY
                    and user_id is not None
                ):
                    token = await self.get_valid_token(server, user_id)
                    if token:
                        headers["Authorization"] = f"Bearer {token.access_token}"
                    else:
                        auth_required.append(server)
                        logger.warning(
                            "Skipping MCP server %s - OAuth token required",
                            server.name,
                        )
                        continue

                # Create SSE client connection
                # Use URL directly as configured (server determines endpoint)
                logger.debug(
                    "Connecting to MCP server %s at %s (headers: %s)",
                    server.name,
                    server.url,
                    {
                        k: "***" if k.lower() == "authorization" else v
                        for k, v in headers.items()
                    },
                )

                # Inject x-user-id header if enabled for this server
                if server.inject_user_id and self.current_user_id is not None:
                    headers["x-user-id"] = str(self.current_user_id)

                # Create a session wrapper with URL and headers
                session = MCPSessionWrapper(server.url, headers, server.name)
                sessions.append(session)

            except Exception as e:
                logger.error(
                    "Failed to connect to MCP server %s: %s", server.name, str(e)
                )

        return sessions, auth_required

    def _parse_unique_tool_name(self, unique_name: str) -> tuple[str, str]:
        """Parse unique tool name back to server name and original tool name.

        Args:
            unique_name: Tool name in format 'server_name__tool_name'

        Returns:
            Tuple of (server_name, original_tool_name)
        """
        if "__" in unique_name:
            parts = unique_name.split("__", 1)
            return parts[0], parts[1]
        # Fallback for tools without prefix
        return "unknown", unique_name

    async def _execute_mcp_tool(
        self,
        unique_tool_name: str,
        args: dict[str, Any],
        tool_contexts: list[MCPToolContext],
    ) -> str:
        """Execute an MCP tool and return the result."""
        server_name, tool_name = self._parse_unique_tool_name(unique_tool_name)

        for ctx in tool_contexts:
            if ctx.server_name == server_name and tool_name in ctx.tools:
                try:
                    logger.debug(
                        "Executing tool %s on server %s with args: %s",
                        tool_name,
                        server_name,
                        args,
                    )
                    result = await ctx.session.call_tool(tool_name, args)
                    if hasattr(result, "content") and result.content:
                        texts = [i.text for i in result.content if hasattr(i, "text")]
                        return "\n".join(texts) if texts else str(result)
                    return str(result)
                except Exception as e:
                    logger.exception("Error executing tool %s: %s", tool_name, e)
                    return f"Error executing tool: {e!s}"

        return f"Tool {tool_name} not found on server {server_name}"

    def _mcp_tool_to_gemini_function(
        self,
        name: str,
        tool_def: dict[str, Any],
        original_name: str | None = None,
    ) -> dict[str, Any] | None:
        """Convert an MCP tool definition to an Interactions function tool.

        Args:
            name: Unique function name (may include server prefix)
            tool_def: MCP tool definition with description and inputSchema
            original_name: Original tool name for description enhancement
        """
        try:
            description = tool_def.get("description", "")
            # Enhance description with original name if using prefixed naming
            if original_name and original_name != name:
                description = f"[{original_name}] {description}"
            input_schema = tool_def.get("inputSchema", {})

            # Fix the schema for Gemini compatibility
            fixed_schema = self._fix_schema_for_gemini(input_schema)

            function: dict[str, Any] = {
                "type": "function",
                "name": name,
                "description": description,
            }
            if fixed_schema:
                function["parameters"] = fixed_schema
            return function
        except Exception as e:
            logger.warning("Failed to convert MCP tool %s: %s", name, str(e))
            return None

    def _fix_schema_for_gemini(self, schema: dict[str, Any]) -> dict[str, Any]:
        """Fix JSON schema for Gemini API compatibility (recursive)."""
        if not isinstance(schema, dict):
            return schema

        result = copy.deepcopy(schema)

        # Remove forbidden fields
        for key in GEMINI_FORBIDDEN_SCHEMA_FIELDS:
            result.pop(key, None)

        # Fix array without items
        if result.get("type") == "array" and "items" not in result:
            result["items"] = {"type": "string"}

        # Recurse into nested schemas
        if isinstance(result.get("items"), dict):
            result["items"] = self._fix_schema_for_gemini(result["items"])

        if isinstance(result.get("properties"), dict):
            result["properties"] = {
                k: self._fix_schema_for_gemini(v)
                for k, v in result["properties"].items()
            }

        for key in ("anyOf", "any_of"):
            if isinstance(result.get(key), list):
                result[key] = [
                    self._fix_schema_for_gemini(item) for item in result[key]
                ]

        return result

    @asynccontextmanager
    async def _mcp_context_manager(
        self, session_wrappers: list[Any]
    ) -> AsyncGenerator[list[MCPToolContext], None]:
        """Context manager to enter all MCP session contexts and fetch tools."""
        async with AsyncExitStack() as stack:
            tool_contexts: list[MCPToolContext] = []

            for wrapper in session_wrappers:
                try:
                    logger.debug(
                        "Connecting to MCP server %s via streamable_http_client",
                        wrapper.name,
                    )
                    # mcp 2.x is built on httpx2, so its client must be httpx2
                    http_client = httpx2.AsyncClient(
                        headers=wrapper.headers,
                        timeout=60.0,
                    )
                    # Register client for cleanup
                    await stack.enter_async_context(http_client)

                    read, write = await stack.enter_async_context(
                        streamable_http_client(
                            url=wrapper.url,
                            http_client=http_client,
                        )
                    )

                    session = await stack.enter_async_context(
                        ClientSession(read, write)
                    )
                    await session.initialize()

                    # Fetch tools from this session
                    tools_result = await session.list_tools()
                    tools_dict = {}
                    for tool in tools_result.tools:
                        tools_dict[tool.name] = {
                            "description": tool.description or "",
                            "inputSchema": tool.input_schema,
                        }

                    ctx = MCPToolContext(
                        session=session,
                        server_name=wrapper.name,
                        tools=tools_dict,
                    )
                    tool_contexts.append(ctx)

                    logger.info(
                        "MCP session initialized for %s with %d tools",
                        wrapper.name,
                        len(tools_dict),
                    )
                except Exception as e:
                    logger.exception(
                        "Failed to initialize MCP session for %s: %s",
                        wrapper.name,
                        str(e),
                    )

            try:
                yield tool_contexts
            except Exception as e:
                logger.exception("Error during MCP session usage: %s", str(e))
                raise

    def _build_mcp_prompt(self, mcp_servers: list[MCPServer]) -> str:
        """Build MCP tool selection prompt from server prompts."""
        return "\n".join(f"- {s.prompt}" for s in mcp_servers if s.prompt)
