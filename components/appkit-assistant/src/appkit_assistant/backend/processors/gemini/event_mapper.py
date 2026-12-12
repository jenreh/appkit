"""Map Interactions stream events and steps to application chunks.

One step-to-chunk mapper serves both paths: streamed events are accumulated
into step dicts (and emit incremental chunks), non-streamed interactions run
the same emitters over ``interaction.steps``.
"""

import json
import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final

from appkit_assistant.backend.processors.gemini.mcp_tools import (
    TOOL_RESULT_PREVIEW_LENGTH,
)
from appkit_assistant.backend.schemas import Chunk
from appkit_assistant.backend.services.chunk_factory import ChunkFactory

logger = logging.getLogger(__name__)

GOOGLE_SEARCH: Final[str] = "google_search"
CODE_EXECUTION: Final[str] = "code_execution"

UsageCallback = Callable[[int | None, int | None], None]
ToolUseCallback = Callable[[str], None]


@dataclass(frozen=True)
class FunctionCall:
    """A function call the model wants executed client-side."""

    id: str
    name: str
    arguments: dict[str, Any]


def _get(obj: Any, name: str, default: Any = None) -> Any:
    if isinstance(obj, dict):
        return obj.get(name, default)
    return getattr(obj, name, default)


def _dump(obj: Any) -> dict[str, Any]:
    """Return a plain dict (``exclude_none``) for a step, delta or dict."""
    if isinstance(obj, dict):
        return {k: v for k, v in obj.items() if v is not None}
    if hasattr(obj, "model_dump"):
        return obj.model_dump(exclude_none=True, mode="json")
    return {}


def _preview(text: str) -> str:
    return text[:TOOL_RESULT_PREVIEW_LENGTH]


def _content_text(content: Any) -> str:
    """Extract text from a result that is a string or a list of blocks."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(t for t in (_get(block, "text") for block in content) if t)
    return "" if content is None else str(content)


class InteractionMapper:
    """Stateful mapper for one model round (one ``interactions.create`` call)."""

    def __init__(
        self,
        chunk_factory: ChunkFactory,
        on_usage: UsageCallback | None = None,
        on_web_search: ToolUseCallback | None = None,
    ) -> None:
        self._cf = chunk_factory
        self._on_usage = on_usage
        self._on_web_search = on_web_search
        self.steps: dict[int, dict[str, Any]] = {}
        self.function_calls: list[FunctionCall] = []
        self.status: str | None = None
        self.error: str | None = None
        self._arg_buffers: dict[int, str] = {}
        self._reasoning_ids: dict[int, str] = {}

    # ------------------------------------------------------------------
    # Results of a round
    # ------------------------------------------------------------------

    @property
    def model_steps(self) -> list[dict[str, Any]]:
        """Steps returned by the model, in order, ready to be sent back."""
        return [self.steps[i] for i in sorted(self.steps)]

    @property
    def requires_action(self) -> bool:
        """Whether the model asked for client-side function execution."""
        return bool(self.function_calls) or self.status == "requires_action"

    # ------------------------------------------------------------------
    # Streaming
    # ------------------------------------------------------------------

    def handle_event(self, event: Any) -> list[Chunk]:
        """Map one stream event to zero or more chunks."""
        match _get(event, "event_type"):
            case "step.start":
                return self._on_step_start(event)
            case "step.delta":
                return self._on_step_delta(event)
            case "step.stop":
                return self._on_step_stop(event)
            case "interaction.completed":
                self._on_completed(_get(event, "interaction"))
            case "interaction.status_update":
                self.status = _get(event, "status") or self.status
            case "error":
                return [self._error_chunk(_get(event, "error"))]
        return []

    def _on_step_start(self, event: Any) -> list[Chunk]:
        index = _get(event, "index", 0)
        step = _dump(_get(event, "step"))
        self.steps[index] = step
        if step.get("type") == "thought":
            self._reasoning_ids[index] = f"thought_{uuid.uuid4().hex[:16]}"
        return []

    def _on_step_delta(self, event: Any) -> list[Chunk]:
        index = _get(event, "index", 0)
        delta = _get(event, "delta")
        step = self.steps.setdefault(index, {})
        match _get(delta, "type"):
            case "text":
                text = _get(delta, "text") or ""
                self._append_text(step, text)
                return [self._cf.text(text, delta=text)] if text else []
            case "thought_summary":
                return self._on_thought_summary(index, step, delta)
            case "thought_signature":
                step["signature"] = _get(delta, "signature")
            case "arguments_delta":
                self._arg_buffers[index] = self._arg_buffers.get(index, "") + (
                    _get(delta, "arguments") or ""
                )
            case "text_annotation_delta":
                return self._annotation_chunks(_get(delta, "annotations"))
            case _:
                for key, value in _dump(delta).items():
                    if key != "type":
                        step[key] = value
        return []

    def _on_thought_summary(
        self, index: int, step: dict[str, Any], delta: Any
    ) -> list[Chunk]:
        text = _content_text([_get(delta, "content")]) if _get(delta, "content") else ""
        if not text:
            return []
        summary = step.setdefault("summary", [])
        if summary and summary[-1].get("type") == "text":
            summary[-1]["text"] += text
        else:
            summary.append({"type": "text", "text": text})
        reasoning_id = self._reasoning_ids.setdefault(
            index, f"thought_{uuid.uuid4().hex[:16]}"
        )
        return [
            self._cf.thinking(text, reasoning_id=reasoning_id, delta=text),
        ]

    def _on_step_stop(self, event: Any) -> list[Chunk]:
        index = _get(event, "index", 0)
        step = self.steps.get(index, {})
        buffered = self._arg_buffers.pop(index, None)
        if buffered:
            try:
                step["arguments"] = json.loads(buffered)
            except json.JSONDecodeError:
                logger.warning("Invalid function call arguments: %s", buffered)
        chunks: list[Chunk] = []
        if step.get("type") == "thought":
            reasoning_id = self._reasoning_ids.pop(index, None)
            if step.get("summary") and reasoning_id:
                chunks.append(
                    self._cf.thinking_result("beendet.", reasoning_id=reasoning_id)
                )
        else:
            chunks.extend(self._finish_step(step))
        return chunks

    def _on_completed(self, interaction: Any) -> None:
        self.status = _get(interaction, "status") or self.status
        self._report_usage(_get(interaction, "usage"))

    # ------------------------------------------------------------------
    # Non-streaming
    # ------------------------------------------------------------------

    def handle_interaction(self, interaction: Any) -> list[Chunk]:
        """Map a complete ``Interaction`` to chunks."""
        self.status = _get(interaction, "status") or self.status
        chunks: list[Chunk] = []
        for index, raw in enumerate(_get(interaction, "steps") or []):
            step = _dump(raw)
            self.steps[index] = step
            chunks.extend(self._emit_full_step(index, step))
        self._report_usage(_get(interaction, "usage"))
        return chunks

    def _emit_full_step(self, index: int, step: dict[str, Any]) -> list[Chunk]:
        chunks: list[Chunk] = []
        match step.get("type"):
            case "model_output":
                for block in step.get("content") or []:
                    if block.get("type") == "text" and block.get("text"):
                        text = block["text"]
                        chunks.append(self._cf.text(text, delta=text))
                    chunks.extend(self._annotation_chunks(block.get("annotations")))
            case "thought":
                text = _content_text(step.get("summary"))
                if text:
                    reasoning_id = f"thought_{index}_{uuid.uuid4().hex[:8]}"
                    chunks.append(
                        self._cf.thinking(text, reasoning_id=reasoning_id, delta=text)
                    )
                    chunks.append(
                        self._cf.thinking_result("beendet.", reasoning_id=reasoning_id)
                    )
            case _:
                chunks.extend(self._finish_step(step))
        return chunks

    # ------------------------------------------------------------------
    # Shared emitters
    # ------------------------------------------------------------------

    def _finish_step(self, step: dict[str, Any]) -> list[Chunk]:
        """Emit chunks for a completed non-text step and collect function calls."""
        match step.get("type"):
            case "function_call":
                self.function_calls.append(
                    FunctionCall(
                        id=step.get("id") or f"call_{uuid.uuid4().hex[:16]}",
                        name=step.get("name", ""),
                        arguments=step.get("arguments") or {},
                    )
                )
            case "google_search_call":
                queries = (step.get("arguments") or {}).get("queries") or []
                text = (
                    f"Suche nach: {queries[0]}" if queries else "Durchsuche das Web..."
                )
                return [
                    self._cf.tool_call(
                        text,
                        tool_name=GOOGLE_SEARCH,
                        tool_id=step.get("id", GOOGLE_SEARCH),
                        server_label=GOOGLE_SEARCH,
                        status="searching",
                    )
                ]
            case "google_search_result":
                if self._on_web_search:
                    self._on_web_search("web_search")
                return [
                    self._cf.tool_result(
                        "Websuche abgeschlossen.",
                        tool_id=step.get("call_id", GOOGLE_SEARCH),
                        status="completed",
                        is_error=bool(step.get("is_error")),
                        server_label=GOOGLE_SEARCH,
                    )
                ]
            case "code_execution_call":
                args = step.get("arguments") or {}
                return [
                    self._cf.tool_call(
                        f"Führe Code aus ({args.get('language', 'python')})",
                        tool_name=CODE_EXECUTION,
                        tool_id=step.get("id", CODE_EXECUTION),
                        server_label=CODE_EXECUTION,
                        status="starting",
                    )
                ]
            case "code_execution_result":
                is_error = bool(step.get("is_error"))
                return [
                    self._cf.tool_result(
                        _preview(_content_text(step.get("result"))),
                        tool_id=step.get("call_id", CODE_EXECUTION),
                        status="error" if is_error else "completed",
                        is_error=is_error,
                        server_label=CODE_EXECUTION,
                    )
                ]
        return []

    def _annotation_chunks(self, annotations: Any) -> list[Chunk]:
        chunks: list[Chunk] = []
        for annotation in annotations or []:
            data = _dump(annotation)
            if data.get("type") != "url_citation":
                continue
            text = data.get("url") or data.get("title")
            if text:
                chunks.append(self._cf.annotation(text, {"annotation": str(data)}))
        return chunks

    def _error_chunk(self, error: Any) -> Chunk:
        message = _get(error, "message") or "Unbekannter Fehler"
        self.error = message
        return self._cf.error(message, error_type=_get(error, "code") or "unknown")

    def _report_usage(self, usage: Any) -> None:
        if not usage or not self._on_usage:
            return
        self._on_usage(
            _get(usage, "total_input_tokens"), _get(usage, "total_output_tokens")
        )

    @staticmethod
    def _append_text(step: dict[str, Any], text: str) -> None:
        content = step.setdefault("content", [])
        if content and content[-1].get("type") == "text":
            content[-1]["text"] += text
        else:
            content.append({"type": "text", "text": text})
