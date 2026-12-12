# ruff: noqa: ARG002, SLF001, S105, S106
"""Tests for the Gemini MCP tooling (sessions, schema fixing, tool execution)."""

from __future__ import annotations

from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock, patch

import httpx2
import pytest
from mcp.types import ListToolsResult, Tool

from appkit_assistant.backend.processors.gemini import (
    GEMINI_FORBIDDEN_SCHEMA_FIELDS,
    GeminiResponsesProcessor,
    MCPSessionWrapper,
    MCPToolContext,
)
from appkit_assistant.backend.schemas import AIModel, MCPAuthType

_PATCH = "appkit_assistant.backend.processors.gemini.processor"
_MCP = "appkit_assistant.backend.processors.gemini.mcp_tools"


def _model(model_id: str = "gemini-2.5-flash") -> AIModel:
    return AIModel(
        id=model_id, text=model_id, model=model_id, stream=True, temperature=0.7
    )


def _make_processor(
    api_key: str = "test-key",
    models: dict[str, AIModel] | None = None,
) -> GeminiResponsesProcessor:
    if models is None:
        models = {"gemini-2.5-flash": _model()}
    with (
        patch(f"{_PATCH}.mcp_oauth_redirect_uri", return_value="https://t/cb"),
        patch(f"{_PATCH}.genai") as mock_genai,
    ):
        mock_genai.Client.return_value = MagicMock()
        return GeminiResponsesProcessor(models=models, api_key=api_key)


def _make_server(
    name: str = "TestMCP",
    url: str = "https://mcp.test/sse",
    headers: str | None = None,
    auth_type: str | None = None,
    prompt: str | None = None,
    inject_user_id: bool = False,
) -> MagicMock:
    server = MagicMock()
    server.name = name
    server.url = url
    server.headers = headers
    server.auth_type = auth_type
    server.prompt = prompt
    server.inject_user_id = inject_user_id
    return server


class TestBuildMcpPrompt:
    def test_prompts(self) -> None:
        proc = _make_processor()
        servers = [
            _make_server(prompt="Use search"),
            _make_server(prompt="Use files"),
        ]
        result = proc._build_mcp_prompt(servers)
        assert "- Use search" in result
        assert "- Use files" in result

    def test_no_prompts(self) -> None:
        proc = _make_processor()
        servers = [_make_server(prompt=None)]
        assert proc._build_mcp_prompt(servers) == ""


class TestFixSchemaForGemini:
    def test_removes_forbidden_fields(self) -> None:
        proc = _make_processor()
        schema = {
            "type": "object",
            "$schema": "http://json-schema.org/draft-07/schema#",
            "title": "Test",
            "additionalProperties": False,
            "properties": {"q": {"type": "string"}},
        }
        result = proc._fix_schema_for_gemini(schema)
        for field in GEMINI_FORBIDDEN_SCHEMA_FIELDS:
            assert field not in result

    def test_fixes_array_without_items(self) -> None:
        proc = _make_processor()
        schema = {"type": "array"}
        result = proc._fix_schema_for_gemini(schema)
        assert result["items"] == {"type": "string"}

    def test_recurse_nested(self) -> None:
        proc = _make_processor()
        schema = {
            "type": "object",
            "properties": {
                "tags": {
                    "type": "array",
                    "title": "Tags",
                }
            },
        }
        result = proc._fix_schema_for_gemini(schema)
        assert "title" not in result["properties"]["tags"]
        assert result["properties"]["tags"]["items"] == {"type": "string"}

    def test_non_dict_passthrough(self) -> None:
        proc = _make_processor()
        assert proc._fix_schema_for_gemini("string") == "string"

    def test_anyof_recurse(self) -> None:
        proc = _make_processor()
        schema = {
            "anyOf": [
                {"type": "string", "title": "A"},
                {"type": "number", "title": "B"},
            ]
        }
        result = proc._fix_schema_for_gemini(schema)
        for item in result["anyOf"]:
            assert "title" not in item


class TestParseUniqueToolName:
    def test_with_prefix(self) -> None:
        proc = _make_processor()
        server, tool = proc._parse_unique_tool_name("GitHub__search")
        assert server == "GitHub"
        assert tool == "search"

    def test_without_prefix(self) -> None:
        proc = _make_processor()
        server, tool = proc._parse_unique_tool_name("search")
        assert server == "unknown"
        assert tool == "search"

    def test_multiple_double_underscores(self) -> None:
        proc = _make_processor()
        server, tool = proc._parse_unique_tool_name("GH__tool__v2")
        assert server == "GH"
        assert tool == "tool__v2"


class TestMcpToolToGeminiFunction:
    def test_basic(self) -> None:
        proc = _make_processor()
        tool_def = {
            "description": "Search tool",
            "inputSchema": {"type": "object", "properties": {"q": {"type": "string"}}},
        }
        result = proc._mcp_tool_to_gemini_function("test__search", tool_def)
        assert result is not None
        assert result["type"] == "function"
        assert result["name"] == "test__search"
        assert result["parameters"]["properties"]["q"] == {"type": "string"}

    def test_with_original_name(self) -> None:
        proc = _make_processor()
        tool_def = {"description": "Search", "inputSchema": {}}
        result = proc._mcp_tool_to_gemini_function(
            "GH__search", tool_def, original_name="search"
        )
        assert result is not None
        assert "[search]" in result["description"]

    def test_empty_schema(self) -> None:
        proc = _make_processor()
        tool_def = {"description": "No params"}
        result = proc._mcp_tool_to_gemini_function("tool", tool_def)
        assert result is not None
        assert "parameters" not in result


class TestCreateMcpSessions:
    @pytest.mark.asyncio
    async def test_basic_session(self) -> None:
        proc = _make_processor()
        server = _make_server(headers="{}")
        sessions, auth = await proc._create_mcp_sessions([server], None)
        assert len(sessions) == 1
        assert isinstance(sessions[0], MCPSessionWrapper)
        assert auth == []

    @pytest.mark.asyncio
    async def test_oauth_no_token_skipped(self) -> None:
        proc = _make_processor()
        server = _make_server(auth_type=MCPAuthType.OAUTH_DISCOVERY, headers="{}")
        proc._mcp_token_service.get_valid_token = AsyncMock(return_value=None)
        sessions, auth = await proc._create_mcp_sessions([server], 1)
        assert len(sessions) == 0
        assert len(auth) == 1

    @pytest.mark.asyncio
    async def test_oauth_with_token(self) -> None:
        proc = _make_processor()
        server = _make_server(auth_type=MCPAuthType.OAUTH_DISCOVERY, headers="{}")
        tok = MagicMock()
        tok.access_token = "ok"
        proc._mcp_token_service.get_valid_token = AsyncMock(return_value=tok)
        sessions, auth = await proc._create_mcp_sessions([server], 1)
        assert len(sessions) == 1
        assert auth == []
        assert sessions[0].headers["Authorization"] == "Bearer ok"

    @pytest.mark.asyncio
    async def test_inject_user_id_header(self) -> None:
        proc = _make_processor()
        proc.current_user_id = 42
        server = _make_server(headers="{}", inject_user_id=True)
        sessions, _ = await proc._create_mcp_sessions([server], None)
        assert sessions[0].headers["x-user-id"] == "42"

    @pytest.mark.asyncio
    async def test_inject_user_id_skipped_when_disabled(self) -> None:
        proc = _make_processor()
        proc.current_user_id = 42
        server = _make_server(headers="{}", inject_user_id=False)
        sessions, _ = await proc._create_mcp_sessions([server], None)
        assert "x-user-id" not in sessions[0].headers

    @pytest.mark.asyncio
    async def test_inject_user_id_skipped_when_no_user(self) -> None:
        proc = _make_processor()
        proc.current_user_id = None
        server = _make_server(headers="{}", inject_user_id=True)
        sessions, _ = await proc._create_mcp_sessions([server], None)
        assert "x-user-id" not in sessions[0].headers


class TestDataClasses:
    def test_mcp_tool_context(self) -> None:
        ctx = MCPToolContext(session=MagicMock(), server_name="test", tools={"a": {}})
        assert ctx.server_name == "test"
        assert "a" in ctx.tools

    def test_mcp_session_wrapper(self) -> None:
        w = MCPSessionWrapper(url="https://test", headers={"X": "1"}, name="s")
        assert w.url == "https://test"
        assert w.name == "s"


class TestExecuteMcpTool:
    @pytest.mark.asyncio
    async def test_successful_execution(self) -> None:
        proc = _make_processor()
        mock_session = AsyncMock()
        mock_result = MagicMock()
        mock_result.content = [MagicMock(text="result text")]
        mock_session.call_tool = AsyncMock(return_value=mock_result)

        ctx = MCPToolContext(
            session=mock_session,
            server_name="TestServer",
            tools={"search": {}},
        )

        result = await proc._execute_mcp_tool(
            "TestServer__search", {"q": "test"}, [ctx]
        )
        assert result == "result text"

    @pytest.mark.asyncio
    async def test_tool_not_found(self) -> None:
        proc = _make_processor()
        ctx = MCPToolContext(
            session=MagicMock(),
            server_name="Other",
            tools={"search": {}},
        )

        result = await proc._execute_mcp_tool("TestServer__search", {}, [ctx])
        assert "not found" in result

    @pytest.mark.asyncio
    async def test_execution_error(self) -> None:
        proc = _make_processor()
        mock_session = AsyncMock()
        mock_session.call_tool = AsyncMock(side_effect=RuntimeError("fail"))

        ctx = MCPToolContext(
            session=mock_session,
            server_name="TestServer",
            tools={"search": {}},
        )

        result = await proc._execute_mcp_tool("TestServer__search", {}, [ctx])
        assert "Error" in result

    @pytest.mark.asyncio
    async def test_no_content_result(self) -> None:
        proc = _make_processor()
        mock_session = AsyncMock()
        mock_result = MagicMock()
        mock_result.content = []
        mock_session.call_tool = AsyncMock(return_value=mock_result)

        ctx = MCPToolContext(
            session=mock_session,
            server_name="TestServer",
            tools={"search": {}},
        )

        result = await proc._execute_mcp_tool("TestServer__search", {}, [ctx])
        # Falls through to str(result)
        assert result is not None


class TestMcpContextManager:
    @pytest.mark.asyncio
    async def test_empty_wrappers(self) -> None:
        proc = _make_processor()
        async with proc._mcp_context_manager([]) as contexts:
            assert contexts == []

    @pytest.mark.asyncio
    async def test_connection_failure_skipped(self) -> None:
        proc = _make_processor()
        wrapper = MCPSessionWrapper("https://invalid", {}, "FailServer")

        with patch(f"{_MCP}.httpx2.AsyncClient", side_effect=RuntimeError("oops")):
            async with proc._mcp_context_manager([wrapper]) as contexts:
                # Should continue with empty contexts
                assert len(contexts) == 0

    @pytest.mark.asyncio
    async def test_passes_httpx2_client_to_transport(self) -> None:
        """mcp 2.x is built on httpx2; an httpx client bypasses its error handling."""
        proc = _make_processor()
        wrapper = MCPSessionWrapper("https://mcp.test", {"h": "v"}, "TestServer")
        seen: list[object] = []

        @asynccontextmanager
        async def _fake_transport(url, *, http_client=None, **kwargs):
            seen.append(http_client)
            yield (MagicMock(), MagicMock())

        @asynccontextmanager
        async def _fake_session(read, write):
            session = MagicMock()
            session.initialize = AsyncMock()
            session.list_tools = AsyncMock(return_value=ListToolsResult(tools=[]))
            yield session

        with (
            patch(f"{_MCP}.streamable_http_client", _fake_transport),
            patch(f"{_MCP}.ClientSession", _fake_session),
        ):
            async with proc._mcp_context_manager([wrapper]):
                pass

        assert len(seen) == 1
        assert isinstance(seen[0], httpx2.AsyncClient)
        assert seen[0].headers["h"] == "v"

    @pytest.mark.asyncio
    async def test_fetches_tools_via_mcp2_api(self) -> None:
        """Real mcp.types objects so attribute-name drift fails this test."""
        proc = _make_processor()
        wrapper = MCPSessionWrapper("https://mcp.test", {"h": "v"}, "TestServer")
        schema = {"type": "object", "properties": {"q": {"type": "string"}}}

        session = MagicMock()
        session.initialize = AsyncMock()
        session.list_tools = AsyncMock(
            return_value=ListToolsResult(
                tools=[Tool(name="search", description="Search", input_schema=schema)]
            )
        )

        @asynccontextmanager
        async def _fake_transport(url, *, http_client=None, **kwargs):
            assert url == "https://mcp.test"
            # mcp 2.0 yields a 2-tuple (read_stream, write_stream)
            yield (MagicMock(), MagicMock())

        @asynccontextmanager
        async def _fake_session(read, write):
            yield session

        with (
            patch(f"{_MCP}.httpx2.AsyncClient", return_value=MagicMock()),
            patch(f"{_MCP}.streamable_http_client", _fake_transport),
            patch(f"{_MCP}.ClientSession", _fake_session),
        ):
            async with proc._mcp_context_manager([wrapper]) as contexts:
                assert len(contexts) == 1
                ctx = contexts[0]
                assert ctx.server_name == "TestServer"
                assert ctx.tools["search"]["description"] == "Search"
                assert ctx.tools["search"]["inputSchema"] == schema

        session.initialize.assert_awaited_once()
