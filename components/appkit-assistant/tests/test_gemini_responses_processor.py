# ruff: noqa: ARG002, SLF001, S105, S106, ASYNC240
"""Tests for GeminiResponsesProcessor on the Interactions API.

Covers init, payload hygiene, streaming and non-streaming, the MCP tool loop,
web search, attachments, skills, statistics, cancellation and errors.
"""

from __future__ import annotations

import asyncio
import base64
import io
import zipfile
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import httpx2
import pytest
from google.genai import interactions
from google.genai._interactions_errors import APIStatusError

from appkit_assistant.backend.processors.gemini import processor as proc_mod
from appkit_assistant.backend.processors.gemini.mcp_tools import MCPToolContext
from appkit_assistant.backend.processors.gemini_responses_processor import (
    GeminiResponsesProcessor,
)
from appkit_assistant.backend.schemas import (
    AIModel,
    Chunk,
    ChunkType,
    MCPAuthType,
    Message,
    MessageType,
)

_PATCH = "appkit_assistant.backend.processors.gemini.processor"


# ============================================================================
# Helpers
# ============================================================================


def _model(model_id: str = "gemini-2.5-flash", **kwargs: Any) -> AIModel:
    kwargs.setdefault("stream", True)
    return AIModel(
        id=model_id, text=model_id, model=model_id, temperature=0.7, **kwargs
    )


def _make_processor(
    api_key: str | None = "test-key", model: AIModel | None = None
) -> GeminiResponsesProcessor:
    model = model or _model()
    with (
        patch(f"{_PATCH}.mcp_oauth_redirect_uri", return_value="https://t/cb"),
        patch(f"{_PATCH}.genai") as mock_genai,
    ):
        mock_genai.Client.return_value = MagicMock()
        return GeminiResponsesProcessor(models={model.id: model}, api_key=api_key)


def _msgs() -> list[Message]:
    return [
        Message(type=MessageType.HUMAN, text="Hello"),
        Message(type=MessageType.ASSISTANT, text="Hi"),
        Message(type=MessageType.HUMAN, text="Test question"),
    ]


def _server(**kwargs: Any) -> MagicMock:
    server = MagicMock()
    server.name = kwargs.get("name", "TestMCP")
    server.url = "https://mcp.test"
    server.headers = "{}"
    server.auth_type = kwargs.get("auth_type")
    server.prompt = kwargs.get("prompt")
    server.inject_user_id = False
    return server


# -- event builders (real SDK types) ---------------------------------------


def _start(index: int, step: dict[str, Any]) -> Any:
    return interactions.StepStart.model_validate(
        {"event_type": "step.start", "index": index, "step": step}
    )


def _delta(index: int, delta: dict[str, Any]) -> Any:
    return interactions.StepDelta.model_validate(
        {"event_type": "step.delta", "index": index, "delta": delta}
    )


def _stop(index: int) -> Any:
    return interactions.StepStop.model_validate(
        {"event_type": "step.stop", "index": index}
    )


def _completed(status: str = "completed", inp: int = 5, out: int = 7) -> Any:
    return interactions.InteractionCompletedEvent.model_validate(
        {
            "event_type": "interaction.completed",
            "interaction": {
                "id": "i1",
                "status": status,
                "usage": {"total_input_tokens": inp, "total_output_tokens": out},
            },
        }
    )


def _text_events(*texts: str, index: int = 0) -> list[Any]:
    events = [_start(index, {"type": "model_output", "content": []})]
    events += [_delta(index, {"type": "text", "text": t}) for t in texts]
    events.append(_stop(index))
    return events


def _fc_events(index: int, call_id: str, name: str, args: dict[str, Any]) -> list[Any]:
    return [
        _start(
            index,
            {"type": "function_call", "id": call_id, "name": name, "arguments": args},
        ),
        _stop(index),
    ]


class _Stream:
    """Async iterator over fake events."""

    def __init__(self, events: list[Any]) -> None:
        self._events = events

    def __aiter__(self) -> AsyncIterator[Any]:
        async def gen() -> AsyncIterator[Any]:
            for e in self._events:
                yield e

        return gen()


def _script(proc: GeminiResponsesProcessor, *rounds: Any) -> AsyncMock:
    """Make ``interactions.create`` return one scripted result per call."""
    results = [_Stream(r) if isinstance(r, list) else r for r in rounds]
    create = AsyncMock(side_effect=results)
    proc.client.aio.interactions.create = create
    return create


async def _collect(proc: GeminiResponsesProcessor, **kwargs: Any) -> list[Chunk]:
    kwargs.setdefault("messages", _msgs())
    kwargs.setdefault("model_id", "gemini-2.5-flash")
    return [c async for c in proc.process(**kwargs)]


def _types(chunks: list[Chunk]) -> list[ChunkType]:
    return [c.type for c in chunks]


@pytest.fixture(autouse=True)
def _no_system_prompt() -> Any:
    with patch.object(
        proc_mod.SystemPromptBuilder, "build", AsyncMock(return_value="SYS")
    ):
        yield


# ============================================================================
# Init
# ============================================================================


class TestInit:
    def test_basic(self) -> None:
        proc = _make_processor()
        assert proc.client is not None
        assert "gemini-2.5-flash" in proc.get_supported_models()
        assert proc._get_event_handlers() == {}

    def test_no_api_key(self) -> None:
        assert _make_processor(api_key=None).client is None

    def test_sdk_retries_disabled(self) -> None:
        # 503 "high demand" carries Retry-After: 30, which the SDK honours on
        # every attempt; with retries the chat would hang for minutes.
        with patch(f"{_PATCH}.genai.Client") as client:
            GeminiResponsesProcessor(
                models={"m": _model()}, api_key="k", oauth_redirect_uri="https://t/cb"
            )
        http_options = client.call_args.kwargs["http_options"]
        assert http_options["retry_options"] == {"attempts": 1}

    def test_client_creation_error(self) -> None:
        with patch(f"{_PATCH}.genai.Client", side_effect=RuntimeError("bad")):
            proc = GeminiResponsesProcessor(
                models={"m": _model()}, api_key="k", oauth_redirect_uri="https://t/cb"
            )
        assert proc.client is None

    def test_require_client(self) -> None:
        with pytest.raises(ValueError, match="not initialized"):
            _make_processor(api_key=None)._require_client()

    @pytest.mark.asyncio
    async def test_no_client(self) -> None:
        with pytest.raises(ValueError, match="not initialized"):
            await _collect(_make_processor(api_key=None))

    @pytest.mark.asyncio
    async def test_unknown_model(self) -> None:
        with pytest.raises(ValueError, match="not supported"):
            await _collect(_make_processor(), model_id="nope")


# ============================================================================
# generation_config / payload hygiene
# ============================================================================


class TestGenerationConfig:
    def test_flash_default(self) -> None:
        cfg = _make_processor()._create_generation_config(_model(), None)
        assert cfg == {
            "temperature": 0.7,
            "thinking_level": "medium",
            "thinking_summaries": "auto",
        }

    def test_pro_default(self) -> None:
        proc = _make_processor()
        cfg = proc._create_generation_config(_model("gemini-3.1-pro-preview"), {})
        assert cfg["thinking_level"] == "high"

    def test_payload_override_thinking(self) -> None:
        cfg = _make_processor()._create_generation_config(
            _model(), {"thinking_level": "low"}
        )
        assert cfg["thinking_level"] == "low"

    def test_internal_and_unknown_keys_dropped(self) -> None:
        payload = {
            "thread_uuid": "t",
            "user_id": 1,
            "web_search_enabled": True,
            "skill_openai_ids": ["a"],
            "bogus": 1,
            "max_output_tokens": 100,
            "top_p": 0.5,
        }
        cfg = _make_processor()._create_generation_config(_model(), payload)
        assert cfg["max_output_tokens"] == 100
        assert cfg["top_p"] == 0.5
        for key in ("thread_uuid", "user_id", "web_search_enabled", "bogus"):
            assert key not in cfg
        assert "skill_openai_ids" not in cfg

    @pytest.mark.asyncio
    async def test_web_search_payload_does_not_crash(self) -> None:
        """Regression: web_search_enabled used to reach GenerateContentConfig."""
        proc = _make_processor(model=_model(supports_search=True))
        create = _script(proc, [*_text_events("ok"), _completed()])
        chunks = await _collect(
            proc, payload={"web_search_enabled": True, "thread_uuid": "t"}
        )
        assert ChunkType.ERROR not in _types(chunks)
        config = create.call_args.kwargs["generation_config"]
        assert "web_search_enabled" not in config


# ============================================================================
# Streaming / non-streaming
# ============================================================================


class TestStreaming:
    @pytest.mark.asyncio
    async def test_text_deltas_and_request_shape(self) -> None:
        proc = _make_processor()
        create = _script(proc, [*_text_events("Hel", "lo"), _completed()])

        chunks = await _collect(proc)

        texts = [c.chunk_metadata["delta"] for c in chunks if c.type == ChunkType.TEXT]
        assert texts == ["Hel", "lo"]
        assert chunks[-1].type == ChunkType.COMPLETION
        kwargs = create.call_args.kwargs
        assert kwargs["stream"] is True
        assert kwargs["store"] is False
        assert kwargs["model"] == "gemini-2.5-flash"
        assert kwargs["system_instruction"] == "SYS"
        assert "tools" not in kwargs
        assert [s["type"] for s in kwargs["input"]] == [
            "user_input",
            "model_output",
            "user_input",
        ]
        assert kwargs["input"][-1]["content"] == [
            {"type": "text", "text": "Test question"}
        ]

    @pytest.mark.asyncio
    async def test_system_message_goes_into_system_instruction(self) -> None:
        proc = _make_processor()
        create = _script(proc, [*_text_events("x"), _completed()])
        msgs = [Message(type=MessageType.SYSTEM, text="Be brief"), *_msgs()]

        await _collect(proc, messages=msgs)

        kwargs = create.call_args.kwargs
        assert kwargs["system_instruction"] == "SYS\nBe brief"
        assert all(s["type"] != "system" for s in kwargs["input"])

    @pytest.mark.asyncio
    async def test_statistics_from_completed(self) -> None:
        proc = _make_processor()
        _script(proc, [*_text_events("x"), _completed(inp=11, out=22)])

        chunks = await _collect(proc)

        stats = chunks[-1].statistics
        assert (stats.input_tokens, stats.output_tokens) == (11, 22)

    @pytest.mark.asyncio
    async def test_thought_summary_chunks(self) -> None:
        proc = _make_processor()
        events = [
            _start(0, {"type": "thought"}),
            _delta(
                0,
                {"type": "thought_summary", "content": {"type": "text", "text": "hm"}},
            ),
            _delta(0, {"type": "thought_signature", "signature": "c2ln"}),
            _stop(0),
            *_text_events("answer", index=1),
            _completed(),
        ]
        _script(proc, events)

        chunks = await _collect(proc)

        kinds = _types(chunks)
        assert ChunkType.THINKING in kinds
        assert ChunkType.THINKING_RESULT in kinds
        thinking = next(c for c in chunks if c.type == ChunkType.THINKING)
        assert thinking.text == "hm"
        assert kinds.index(ChunkType.THINKING_RESULT) < kinds.index(ChunkType.TEXT)

    @pytest.mark.asyncio
    async def test_error_event(self) -> None:
        proc = _make_processor()
        err = interactions.ErrorEvent.model_validate(
            {"event_type": "error", "error": {"code": "x", "message": "boom"}}
        )
        _script(proc, [err])

        chunks = await _collect(proc)

        errors = [c for c in chunks if c.type == ChunkType.ERROR]
        assert [e.text for e in errors] == ["boom"]

    @pytest.mark.asyncio
    async def test_failed_status_yields_error(self) -> None:
        proc = _make_processor()
        _script(proc, [_completed(status="failed")])

        chunks = await _collect(proc)

        assert ChunkType.ERROR in _types(chunks)

    @pytest.mark.asyncio
    async def test_cancellation(self) -> None:
        proc = _make_processor()
        _script(proc, [*_text_events("a", "b"), _completed()])
        token = asyncio.Event()
        token.set()

        chunks = await _collect(proc, cancellation_token=token)

        assert ChunkType.TEXT not in _types(chunks)

    @pytest.mark.asyncio
    async def test_cancellation_between_events(self) -> None:
        proc = _make_processor()
        token = asyncio.Event()

        async def events() -> AsyncIterator[Any]:
            yield _start(0, {"type": "model_output", "content": []})
            yield _delta(0, {"type": "text", "text": "a"})
            token.set()
            yield _delta(0, {"type": "text", "text": "b"})

        class _Gen:
            def __aiter__(self) -> AsyncIterator[Any]:
                return events()

        proc.client.aio.interactions.create = AsyncMock(return_value=_Gen())

        chunks = await _collect(proc, cancellation_token=token)

        assert [c.text for c in chunks if c.type == ChunkType.TEXT] == ["a"]

    @pytest.mark.asyncio
    async def test_exception_yields_error(self) -> None:
        proc = _make_processor()
        proc.client.aio.interactions.create = AsyncMock(
            side_effect=RuntimeError("API error")
        )

        chunks = await _collect(proc)

        assert [c.type for c in chunks] == [ChunkType.ERROR]
        assert "API error" in chunks[0].text

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("status", "error_type", "phrase"),
        [
            (503, "service_unavailable", "überlastet"),
            (429, "rate_limited", "Anfragelimit"),
        ],
    )
    async def test_overload_status_gets_german_message(
        self, status: int, error_type: str, phrase: str
    ) -> None:
        proc = _make_processor()
        response = httpx2.Response(status, request=httpx2.Request("POST", "https://x"))
        error = APIStatusError.generate(status, {"error": {}}, None, response)
        proc.client.aio.interactions.create = AsyncMock(side_effect=error)

        chunks = await _collect(proc)

        assert [c.type for c in chunks] == [ChunkType.ERROR]
        assert phrase in chunks[0].text
        assert "Error code" not in chunks[0].text
        assert chunks[0].chunk_metadata["error_type"] == error_type

    @pytest.mark.asyncio
    async def test_non_streaming(self) -> None:
        proc = _make_processor(model=_model(stream=False))
        interaction = interactions.Interaction.model_validate(
            {
                "id": "i",
                "status": "completed",
                "steps": [
                    {"type": "thought", "summary": [{"type": "text", "text": "t"}]},
                    {
                        "type": "model_output",
                        "content": [{"type": "text", "text": "Full answer"}],
                    },
                ],
                "usage": {"total_input_tokens": 3, "total_output_tokens": 4},
            }
        )
        create = _script(proc, interaction)

        chunks = await _collect(proc)

        assert create.call_args.kwargs["stream"] is False
        assert [c.text for c in chunks if c.type == ChunkType.TEXT] == ["Full answer"]
        assert ChunkType.THINKING in _types(chunks)
        assert (
            chunks[-1].statistics.input_tokens,
            chunks[-1].statistics.output_tokens,
        ) == (3, 4)


# ============================================================================
# MCP tool loop
# ============================================================================


def _patch_mcp(proc: GeminiResponsesProcessor, call_tool: Any) -> None:
    """Make the processor connect to one fake MCP server with one tool."""
    ctx = MCPToolContext(
        session=MagicMock(call_tool=call_tool),
        server_name="Srv",
        tools={"search": {"description": "d", "inputSchema": {"type": "object"}}},
    )

    @asynccontextmanager
    async def _cm(_wrappers: list[Any]) -> AsyncIterator[list[MCPToolContext]]:
        yield [ctx]

    proc._mcp_context_manager = _cm
    proc._create_mcp_sessions = AsyncMock(return_value=([MagicMock()], []))


def _tool_result(text: str) -> MagicMock:
    item = MagicMock()
    item.text = text
    return MagicMock(content=[item])


class TestToolLoop:
    @pytest.mark.asyncio
    async def test_function_call_round_trip(self) -> None:
        proc = _make_processor()
        call_tool = AsyncMock(return_value=_tool_result("found it"))
        _patch_mcp(proc, call_tool)
        create = _script(
            proc,
            [
                _start(0, {"type": "thought", "signature": "c2ln"}),
                _stop(0),
                *_fc_events(1, "c1", "Srv__search", {"q": "x"}),
                _completed(status="requires_action", inp=2, out=3),
            ],
            [*_text_events("Done"), _completed(inp=4, out=5)],
        )

        chunks = await _collect(proc, mcp_servers=[_server()])

        call_tool.assert_awaited_once_with("search", {"q": "x"})
        kinds = _types(chunks)
        assert ChunkType.TOOL_CALL in kinds
        assert ChunkType.TOOL_RESULT in kinds
        call = next(c for c in chunks if c.type == ChunkType.TOOL_CALL)
        assert call.text == "Benutze Werkzeug: Srv.search"
        # Request 1 carries the function tool, request 2 the results
        first, second = (c.kwargs for c in create.call_args_list)
        assert first["tools"][0]["name"] == "Srv__search"
        steps = second["input"]
        assert steps[-3]["type"] == "thought"
        assert steps[-3]["signature"] == "c2ln"
        assert steps[-2] == {
            "type": "function_call",
            "id": "c1",
            "name": "Srv__search",
            "arguments": {"q": "x"},
        }
        assert steps[-1] == {
            "type": "function_result",
            "call_id": "c1",
            "name": "Srv__search",
            "result": "found it",
            "is_error": False,
        }
        # Usage accumulates across rounds
        stats = chunks[-1].statistics
        assert (stats.input_tokens, stats.output_tokens) == (6, 8)

    @pytest.mark.asyncio
    async def test_arguments_delta_accumulation(self) -> None:
        proc = _make_processor()
        call_tool = AsyncMock(return_value=_tool_result("ok"))
        _patch_mcp(proc, call_tool)
        _script(
            proc,
            [
                _start(
                    0,
                    {
                        "type": "function_call",
                        "id": "c9",
                        "name": "Srv__search",
                        "arguments": {},
                    },
                ),
                _delta(0, {"type": "arguments_delta", "arguments": '{"q": '}),
                _delta(0, {"type": "arguments_delta", "arguments": '"abc"}'}),
                _stop(0),
                _completed(status="requires_action"),
            ],
            [*_text_events("fin"), _completed()],
        )

        await _collect(proc, mcp_servers=[_server()])

        call_tool.assert_awaited_once_with("search", {"q": "abc"})

    @pytest.mark.asyncio
    async def test_tool_error_flagged(self) -> None:
        proc = _make_processor()
        _patch_mcp(proc, AsyncMock(side_effect=RuntimeError("down")))
        create = _script(
            proc,
            [*_fc_events(0, "c1", "Srv__search", {}), _completed("requires_action")],
            [*_text_events("fin"), _completed()],
        )

        chunks = await _collect(proc, mcp_servers=[_server()])

        result = next(c for c in chunks if c.type == ChunkType.TOOL_RESULT)
        assert result.chunk_metadata["error"] == "True"
        assert create.call_args.kwargs["input"][-1]["is_error"] is True

    @pytest.mark.asyncio
    async def test_max_rounds_cap(self) -> None:
        proc = _make_processor()
        _patch_mcp(proc, AsyncMock(return_value=_tool_result("r")))
        create = AsyncMock(
            side_effect=lambda **_: _Stream(
                [*_fc_events(0, "c", "Srv__search", {}), _completed("requires_action")]
            )
        )
        proc.client.aio.interactions.create = create

        chunks = await _collect(proc, mcp_servers=[_server()])

        assert create.await_count == proc_mod.MAX_TOOL_ROUNDS
        assert chunks[-1].type == ChunkType.COMPLETION

    @pytest.mark.asyncio
    async def test_pending_auth_chunks(self) -> None:
        proc = _make_processor()
        server = _server(auth_type=MCPAuthType.OAUTH_DISCOVERY)
        proc._create_mcp_sessions = AsyncMock(return_value=([], [server]))
        proc.yield_pending_auth_chunks = MagicMock(
            side_effect=lambda: _agen([proc.chunk_factory.auth_required("TestMCP")])
        )
        _script(proc, [*_text_events("x"), _completed()])

        chunks = await _collect(proc, mcp_servers=[server])

        assert chunks[-1].type == ChunkType.AUTH_REQUIRED
        assert ChunkType.COMPLETION in _types(chunks)


async def _agen(items: list[Chunk]) -> AsyncIterator[Chunk]:
    for item in items:
        yield item


# ============================================================================
# Web search
# ============================================================================


def _search_events() -> list[Any]:
    return [
        _start(
            0,
            {
                "type": "google_search_call",
                "id": "s1",
                "arguments": {"queries": ["wetter"]},
            },
        ),
        _stop(0),
        _start(
            1,
            {
                "type": "google_search_result",
                "call_id": "s1",
                "result": [{"search_suggestions": "x"}],
            },
        ),
        _stop(1),
        _start(2, {"type": "model_output", "content": []}),
        _delta(2, {"type": "text", "text": "Sonnig"}),
        _delta(
            2,
            {
                "type": "text_annotation_delta",
                "annotations": [
                    {
                        "type": "url_citation",
                        "url": "https://wetter.example",
                        "title": "Wetter",
                    }
                ],
            },
        ),
        _stop(2),
        _completed(),
    ]


class TestWebSearch:
    @pytest.mark.asyncio
    async def test_tools_injected_when_enabled(self) -> None:
        proc = _make_processor(model=_model(supports_search=True))
        create = _script(proc, [*_text_events("x"), _completed()])

        await _collect(proc, payload={"web_search_enabled": True})

        assert create.call_args.kwargs["tools"] == [
            {"type": "google_search"},
            {"type": "url_context"},
        ]

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("supports", "payload"),
        [(False, {"web_search_enabled": True}), (True, {}), (True, None)],
    )
    async def test_not_injected(self, supports: bool, payload: Any) -> None:
        proc = _make_processor(model=_model(supports_search=supports))
        create = _script(proc, [*_text_events("x"), _completed()])

        await _collect(proc, payload=payload)

        assert "tools" not in create.call_args.kwargs

    @pytest.mark.asyncio
    async def test_search_chunks_annotation_and_statistics(self) -> None:
        proc = _make_processor(model=_model(supports_search=True))
        _script(proc, _search_events())

        chunks = await _collect(proc, payload={"web_search_enabled": True})

        call = next(c for c in chunks if c.type == ChunkType.TOOL_CALL)
        assert call.chunk_metadata["server_label"] == "google_search"
        assert call.text == "Suche nach: wetter"
        result = next(c for c in chunks if c.type == ChunkType.TOOL_RESULT)
        assert result.chunk_metadata["tool_id"] == "s1"
        annotation = next(c for c in chunks if c.type == ChunkType.ANNOTATION)
        assert annotation.text == "https://wetter.example"
        assert chunks[-1].statistics.tool_uses == {"web_search": 1}


# ============================================================================
# Code execution chunks
# ============================================================================


class TestCodeExecution:
    @pytest.mark.asyncio
    async def test_call_and_capped_result(self) -> None:
        proc = _make_processor()
        long = "x" * 2000
        _script(
            proc,
            [
                _start(
                    0,
                    {
                        "type": "code_execution_call",
                        "id": "e1",
                        "arguments": {"code": "print(1)", "language": "python"},
                    },
                ),
                _stop(0),
                _start(
                    1,
                    {"type": "code_execution_result", "call_id": "e1", "result": long},
                ),
                _stop(1),
                _completed(),
            ],
        )

        chunks = await _collect(proc)

        call = next(c for c in chunks if c.type == ChunkType.TOOL_CALL)
        assert call.chunk_metadata["server_label"] == "code_execution"
        result = next(c for c in chunks if c.type == ChunkType.TOOL_RESULT)
        assert len(result.text) == 500


# ============================================================================
# Attachments
# ============================================================================


def _file(tmp_path: Path, name: str, data: bytes = b"data") -> str:
    path = tmp_path / name
    path.write_bytes(data)
    return str(path)


class TestAttachments:
    @pytest.mark.asyncio
    async def test_all_types(self, tmp_path: Path) -> None:
        proc = _make_processor(model=_model(supports_attachments=True))
        create = _script(proc, [*_text_events("x"), _completed()])
        files = [
            _file(tmp_path, "a.png", b"png"),
            _file(tmp_path, "b.pdf", b"pdf"),
            _file(tmp_path, "c.md", b"# Title"),
            _file(tmp_path, "d.csv", b"a,b"),
        ]

        chunks = await _collect(proc, files=files)

        assert ChunkType.ERROR not in _types(chunks)
        steps = create.call_args.kwargs["input"]
        content = steps[-1]["content"]
        assert content[0] == {
            "type": "image",
            "data": base64.b64encode(b"png").decode(),
            "mime_type": "image/png",
        }
        assert content[1] == {
            "type": "document",
            "data": base64.b64encode(b"pdf").decode(),
            "mime_type": "application/pdf",
        }
        assert content[2] == {"type": "text", "text": "Datei: c.md\n\n# Title"}
        assert content[3]["text"].startswith("Datei: d.csv")
        assert content[-1] == {"type": "text", "text": "Test question"}
        # attachments only go to the current turn
        assert steps[0]["content"] == [{"type": "text", "text": "Hello"}]
        assert not any(Path(f).exists() for f in files)

    @pytest.mark.asyncio
    async def test_office_files_are_reported(self, tmp_path: Path) -> None:
        proc = _make_processor(model=_model(supports_attachments=True))
        create = _script(proc, [*_text_events("x"), _completed()])
        docx = _file(tmp_path, "report.docx")

        chunks = await _collect(proc, files=[docx])

        errors = [c for c in chunks if c.type == ChunkType.ERROR]
        assert len(errors) == 1
        assert "report.docx" in errors[0].text
        assert errors[0].chunk_metadata["error_type"] == "unsupported_attachment"
        assert create.call_args.kwargs["input"][-1]["content"] == [
            {"type": "text", "text": "Test question"}
        ]
        assert not Path(docx).exists()

    @pytest.mark.asyncio
    async def test_ignored_without_support(self, tmp_path: Path) -> None:
        proc = _make_processor(model=_model(supports_attachments=False))
        create = _script(proc, [*_text_events("x"), _completed()])
        png = _file(tmp_path, "a.png")

        await _collect(proc, files=[png])

        assert len(create.call_args.kwargs["input"][-1]["content"]) == 1

    @pytest.mark.asyncio
    async def test_invalid_file_skipped(self, tmp_path: Path) -> None:
        proc = _make_processor(model=_model(supports_attachments=True))
        create = _script(proc, [*_text_events("x"), _completed()])

        await _collect(proc, files=[str(tmp_path / "missing.png")])

        assert len(create.call_args.kwargs["input"][-1]["content"]) == 1


# ============================================================================
# Skills
# ============================================================================


def _skill(name: str = "pdf-tools", files: dict[str, bytes] | None = None) -> MagicMock:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for path, data in (files or {"SKILL.md": b"---\nname: x\n---\n"}).items():
            zf.writestr(path, data)
    skill = MagicMock()
    skill.name = name
    skill.description = "Does PDFs"
    skill.bundle = buf.getvalue()
    return skill


@asynccontextmanager
async def _fake_session() -> AsyncIterator[MagicMock]:
    yield MagicMock()


class TestSkills:
    @pytest.mark.asyncio
    async def test_environment_and_tool(self) -> None:
        proc = _make_processor(model=_model(supports_skills=True))
        create = _script(proc, [*_text_events("x"), _completed()])
        repo = MagicMock(find_active_with_bundle=AsyncMock(return_value=[_skill()]))

        with (
            patch(f"{_PATCH}.skill_repo", repo),
            patch(f"{_PATCH}.get_asyncdb_session", _fake_session),
        ):
            await _collect(proc, payload={"skill_openai_ids": ["gemini:1"]})

        kwargs = create.call_args.kwargs
        assert repo.find_active_with_bundle.await_args.args[1:] == (
            ["gemini:1"],
            "gemini",
        )
        assert {"type": "code_execution"} in kwargs["tools"]
        env = kwargs["environment"]
        assert env["type"] == "remote"
        assert env["sources"][0]["target"] == ".agents/skills/pdf-tools/SKILL.md"
        assert env["sources"][0]["encoding"] == "base64"
        assert ".agents/skills/pdf-tools/SKILL.md" in kwargs["system_instruction"]
        assert "pdf-tools: Does PDFs" in kwargs["system_instruction"]
        assert kwargs["store"] is False

    @pytest.mark.asyncio
    async def test_store_flag_for_skills(self) -> None:
        proc = _make_processor(model=_model(supports_skills=True))
        proc.store_for_skills = True
        create = _script(proc, [*_text_events("x"), _completed()])
        repo = MagicMock(find_active_with_bundle=AsyncMock(return_value=[_skill()]))

        with (
            patch(f"{_PATCH}.skill_repo", repo),
            patch(f"{_PATCH}.get_asyncdb_session", _fake_session),
        ):
            await _collect(proc, payload={"skill_openai_ids": ["gemini:1"]})

        assert create.call_args.kwargs["store"] is True

    @pytest.mark.asyncio
    async def test_size_cap_yields_error(self) -> None:
        proc = _make_processor(model=_model(supports_skills=True))
        create = _script(proc, [*_text_events("x"), _completed()])
        big = _skill(files={"SKILL.md": b"x" * (6 * 1024 * 1024)})
        repo = MagicMock(find_active_with_bundle=AsyncMock(return_value=[big]))

        with (
            patch(f"{_PATCH}.skill_repo", repo),
            patch(f"{_PATCH}.get_asyncdb_session", _fake_session),
        ):
            chunks = await _collect(proc, payload={"skill_openai_ids": ["gemini:1"]})

        assert [c.chunk_metadata["error_type"] for c in chunks] == ["skills_too_large"]
        create.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_not_used_without_support_or_ids(self) -> None:
        proc = _make_processor(model=_model(supports_skills=False))
        create = _script(proc, [*_text_events("x"), _completed()])

        await _collect(proc, payload={"skill_openai_ids": ["gemini:1"]})

        assert "environment" not in create.call_args.kwargs
