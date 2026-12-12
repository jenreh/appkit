"""Inject A2UI surfaces after MCP tool results (``org.a2ui/ui`` extension).

The LLM provider performs the MCP calls, so the assistant only sees tool
call/result chunks. For tools that link an ``a2ui://`` template, the result
text is bound to the template through a direct MCP connection and emitted as
an ``A2UI_VIEW`` chunk.
"""

import logging

from appkit_assistant.backend.database.models import MCPServer
from appkit_assistant.backend.schemas import A2uiToolInfo, Chunk, ChunkType
from appkit_assistant.backend.services.a2ui_mcp_service import A2uiMcpService

logger = logging.getLogger(__name__)


def _bare(name: str) -> str:
    return name.split(".", 1)[-1] if "." in name else name


class A2uiInjector:
    """Turns TOOL_RESULT chunks of A2UI tools into A2UI_VIEW chunks."""

    def __init__(
        self,
        service: A2uiMcpService,
        servers: dict[int, MCPServer],
        registry: dict[str, A2uiToolInfo],
        user_id: int,
    ) -> None:
        self._service = service
        self._servers = servers
        self._registry = registry
        self._user_id = user_id
        self._pending: dict[str, str] = {}

    @classmethod
    async def discover(
        cls,
        mcp_servers: list[MCPServer],
        user_id: int,
        service: A2uiMcpService | None = None,
    ) -> "A2uiInjector | None":
        """Build an injector, or None when no server offers A2UI tools."""
        service = service or A2uiMcpService()
        registry: dict[str, A2uiToolInfo] = {}
        for server in mcp_servers:
            for tool in await service.discover_a2ui_tools(server, user_id):
                registry[tool.tool_name] = tool
        if not registry:
            return None
        servers = {s.id: s for s in mcp_servers if s.id is not None}
        logger.info("Discovered %d A2UI tools", len(registry))
        return cls(service, servers, registry, user_id)

    async def view_chunks(self, chunks: list[Chunk]) -> list[Chunk]:
        """Return A2UI_VIEW chunks for the A2UI tool results in ``chunks``."""
        out: list[Chunk] = []
        for chunk in chunks:
            meta = chunk.chunk_metadata
            tool_id = meta.get("tool_id", "")
            if chunk.type == ChunkType.TOOL_CALL:
                name = _bare(meta.get("tool_name") or "")
                if tool_id and name in self._registry:
                    self._pending.setdefault(tool_id, name)
            elif chunk.type == ChunkType.TOOL_RESULT and tool_id in self._pending:
                name = self._pending.pop(tool_id)
                if meta.get("error") in (True, "True"):
                    continue
                if view := await self._build(name, chunk.text):
                    out.append(view)
        return out

    async def _build(self, tool_name: str, text: str) -> Chunk | None:
        info = self._registry[tool_name]
        server = self._servers.get(info.server_id)
        if server is None:
            return None
        view = await self._service.build_view(server, self._user_id, info, text)
        if view is None:
            logger.debug("No A2UI view for tool %s", tool_name)
            return None
        return Chunk(
            type=ChunkType.A2UI_VIEW,
            text="",
            chunk_metadata={"view": view.model_dump_json()},
        )
