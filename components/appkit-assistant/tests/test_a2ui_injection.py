"""A2UI chunk injection + accumulator, against a real FastMCP 4 server."""

import json
from unittest.mock import MagicMock

import pytest

from appkit_assistant.backend.schemas import Chunk, ChunkType, MCPAuthType
from appkit_assistant.backend.services.a2ui_mcp_service import A2uiMcpService
from appkit_assistant.backend.services.response_accumulator import ResponseAccumulator
from appkit_assistant.state.thread.a2ui_injection import A2uiInjector

from .test_a2ui_fixture_server import serve


@pytest.fixture(autouse=True)
def _clear() -> None:
    A2uiMcpService._a2ui_tool_cache.clear()
    A2uiMcpService._template_cache.clear()


def _server(url: str) -> MagicMock:
    s = MagicMock()
    s.id, s.name, s.url = 4, "Fix", url
    s.auth_type, s.headers = MCPAuthType.NONE, "{}"
    return s


def _call(tool_id: str, name: str) -> Chunk:
    return Chunk(
        type=ChunkType.TOOL_CALL,
        text="",
        chunk_metadata={"tool_id": tool_id, "tool_name": name},
    )


def _result(tool_id: str, text: str, error: bool = False) -> Chunk:
    meta = {"tool_id": tool_id}
    if error:
        meta["error"] = "True"
    return Chunk(type=ChunkType.TOOL_RESULT, text=text, chunk_metadata=meta)


@pytest.mark.asyncio
async def test_injects_view_chunk_and_accumulates() -> None:
    async with serve() as url:
        inj = await A2uiInjector.discover([_server(url)], 1)
        assert inj is not None
        chunks = await inj.view_chunks(
            [
                _call("a", "Fix.dashboard"),
                _result("a", json.dumps({"title": "Q3"})),
                _call("b", "plain"),
                _result("b", "hi"),
                _call("c", "dashboard"),
                _result("c", "{}", error=True),
            ]
        )
    assert len(chunks) == 1
    acc = ResponseAccumulator()
    acc.process_chunk(chunks[0])
    assert acc.a2ui_views[0].surface_id == "dash"
    assert "Q3" in acc.a2ui_views[0].messages_json


@pytest.mark.asyncio
async def test_no_a2ui_tools_returns_none() -> None:
    assert await A2uiInjector.discover([_server("http://127.0.0.1:9/m")], 1) is None


def test_bad_view_chunk_is_ignored() -> None:
    acc = ResponseAccumulator()
    acc.process_chunk(
        Chunk(type=ChunkType.A2UI_VIEW, text="", chunk_metadata={"view": "{"})
    )
    assert acc.a2ui_views == []
