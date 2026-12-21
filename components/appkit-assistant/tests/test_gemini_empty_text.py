"""Gemini processor: blank text blocks never reach the Interactions API."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import pytest

from appkit_assistant.backend.schemas import Message, MessageType

from .test_gemini_responses_processor import (
    _collect,
    _completed,
    _fc_events,
    _file,
    _make_processor,
    _model,
    _no_system_prompt,  # noqa: F401 - autouse fixture
    _patch_mcp,
    _script,
    _server,
    _start,
    _stop,
    _text_events,
    _tool_result,
)

# ============================================================================
# Empty text blocks (the API rejects them with "Missing text")
# ============================================================================


def _text_blocks(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        block
        for step in steps
        for key in ("content", "summary")
        for block in step.get(key) or []
        if block.get("type") == "text"
    ]


class TestEmptyText:
    @pytest.mark.asyncio
    async def test_empty_history_message_dropped(self) -> None:
        proc = _make_processor()
        create = _script(proc, [*_text_events("x"), _completed()])
        messages = [
            Message(type=MessageType.HUMAN, text="Hello"),
            Message(type=MessageType.ASSISTANT, text=""),
            Message(type=MessageType.HUMAN, text="Again"),
        ]

        await _collect(proc, messages=messages)

        steps = create.call_args.kwargs["input"]
        assert [s["type"] for s in steps] == ["user_input", "user_input"]
        assert all(b["text"] for b in _text_blocks(steps))

    @pytest.mark.asyncio
    async def test_attachment_without_text(self, tmp_path: Path) -> None:
        proc = _make_processor(model=_model(supports_attachments=True))
        create = _script(proc, [*_text_events("x"), _completed()])
        messages = [Message(type=MessageType.HUMAN, text="")]

        await _collect(proc, messages=messages, files=[_file(tmp_path, "a.png")])

        content = create.call_args.kwargs["input"][-1]["content"]
        assert [b["type"] for b in content] == ["image"]

    @pytest.mark.asyncio
    async def test_empty_model_output_in_tool_round(self) -> None:
        proc = _make_processor()
        _patch_mcp(proc, AsyncMock(return_value=_tool_result("ok")))
        create = _script(
            proc,
            [
                _start(
                    0, {"type": "thought", "summary": [{"type": "text", "text": ""}]}
                ),
                _stop(0),
                _start(
                    1,
                    {"type": "model_output", "content": [{"type": "text", "text": ""}]},
                ),
                _stop(1),
                *_fc_events(2, "c1", "Srv__search", {}),
                _completed("requires_action"),
            ],
            [*_text_events("fin"), _completed()],
        )

        await _collect(proc, mcp_servers=[_server()])

        steps = create.call_args.kwargs["input"]
        assert [s["type"] for s in steps[3:]] == [
            "thought",
            "function_call",
            "function_result",
        ]
        assert all(b["text"] for b in _text_blocks(steps))
