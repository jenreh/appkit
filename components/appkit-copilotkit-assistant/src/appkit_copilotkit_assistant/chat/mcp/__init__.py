"""MCP servers of the admin UI as tools, app pages and surfaces of a chat."""

from appkit_copilotkit_assistant.chat.mcp.access import (
    MCP_AUTH_REQUIRED,
    available_servers,
    selected_servers,
    server_headers,
    server_prompts,
    sign_in_url,
)
from appkit_copilotkit_assistant.chat.mcp.app_pages import answer_app_page
from appkit_copilotkit_assistant.chat.mcp.surfaces import ServerSurfaces
from appkit_copilotkit_assistant.chat.mcp.toolset import (
    McpServerToolset,
    connect,
    server_toolsets,
)

__all__ = [
    "MCP_AUTH_REQUIRED",
    "McpServerToolset",
    "ServerSurfaces",
    "answer_app_page",
    "available_servers",
    "connect",
    "selected_servers",
    "server_headers",
    "server_prompts",
    "server_toolsets",
    "sign_in_url",
]
