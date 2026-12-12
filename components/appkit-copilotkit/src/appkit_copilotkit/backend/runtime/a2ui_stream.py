"""Progressive A2UI over AG-UI: turn ``render_a2ui`` arg deltas into snapshots.

A port of the parts of ``@ag-ui/a2ui-middleware`` we need. It watches the
event stream of a run; for every ``render_a2ui`` tool call it

1. emits a ``building`` lifecycle snapshot on ``TOOL_CALL_START``,
2. extracts the (partial) ``spec`` argument from the streamed JSON args and
   feeds it to a ``SurfaceStream``, emitting a replacing ``ACTIVITY_SNAPSHOT``
   with the operations so far (throttled),
3. reports ``retrying`` when the tool answers with a retry prompt and
   ``failed`` when the run ends without a successful render.

The tool's own ``ToolReturn`` snapshot (same ``messageId``) replaces the
streamed one at the end. Pure and synchronous; ``wrap`` adapts it to a stream.
"""

import logging
import re
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from typing import Any

from ag_ui.core import (
    ActivitySnapshotEvent,
    BaseEvent,
    EventType,
    RunErrorEvent,
    RunFinishedEvent,
    ToolCallArgsEvent,
    ToolCallResultEvent,
    ToolCallStartEvent,
)

from appkit_a2ui.catalogs import get_catalog
from appkit_a2ui.constants import (
    A2UI_ACTIVITY_TYPE,
    A2UI_OPERATIONS_KEY,
    APPKIT_MANTINE_CATALOG_ID,
)
from appkit_a2ui.streaming import SpecFormat, SurfaceStream, detect_format
from appkit_copilotkit.a2ui_surfaces import RENDER_TOOL, STATUS_RENDERED, message_id_for

logger = logging.getLogger(__name__)

_HIGH_SURROGATES = range(0xD800, 0xDC00)
MIN_INTERVAL_S = 0.05
MAX_ATTEMPTS = 3

_ESCAPES = {
    '"': '"',
    "\\": "\\",
    "/": "/",
    "b": "\b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
}
_KEY_VALUE = re.compile(r'"(surface_id|catalog_id)"\s*:\s*"((?:[^"\\]|\\.)*)"')
_SPEC_START = re.compile(r'"spec"\s*:\s*"')


class PartialArgs:
    """Incrementally read ``surface_id``, ``catalog_id`` and ``spec`` from JSON args."""

    def __init__(self) -> None:
        self.buffer = ""
        self.surface_id: str | None = None
        self.catalog_id: str | None = None
        self.spec_done = False
        self._spec_at: int | None = None
        self._consumed = 0

    def feed(self, delta: str) -> str:
        """Add a delta; returns the newly decoded characters of ``spec``."""
        self.buffer += delta
        for key, raw in _KEY_VALUE.findall(self.buffer):
            value = _unescape(raw)[0]
            if key == "surface_id" and self.surface_id is None:
                self.surface_id = value
            elif key == "catalog_id" and self.catalog_id is None:
                self.catalog_id = value
        if self._spec_at is None:
            match = _SPEC_START.search(self.buffer)
            if match is None:
                return ""
            self._spec_at = match.end()
        if self.spec_done:
            return ""
        raw = self.buffer[self._spec_at + self._consumed :]
        end = _closing_quote(raw)
        chunk = raw if end is None else raw[:end]
        text, used = _unescape(chunk)
        self._consumed += used
        self.spec_done = end is not None
        return text


def _closing_quote(raw: str) -> int | None:
    i = 0
    while i < len(raw):
        if raw[i] == "\\":
            i += 2
            continue
        if raw[i] == '"':
            return i
        i += 1
    return None


def _unescape(raw: str) -> tuple[str, int]:
    """Decode complete JSON escapes; returns ``(text, raw chars consumed)``."""
    out: list[str] = []
    i = 0
    while i < len(raw):
        ch = raw[i]
        if ch != "\\":
            out.append(ch)
            i += 1
            continue
        if i + 1 >= len(raw):
            break
        nxt = raw[i + 1]
        if nxt == "u":
            if i + 6 > len(raw):
                break
            code = int(raw[i + 2 : i + 6], 16)
            if code in _HIGH_SURROGATES:  # high surrogate: wait for its pair
                if i + 12 > len(raw):
                    break
                low = raw[i + 8 : i + 12]
                code = 0x10000 + ((code - 0xD800) << 10) + (int(low, 16) - 0xDC00)  # noqa: PLR2004
                i += 6
            out.append(chr(code))
            i += 6
        else:
            out.append(_ESCAPES.get(nxt, nxt))
            i += 2
    return "".join(out), i


@dataclass
class _Call:
    tool_call_id: str
    message_id: str
    args: PartialArgs = field(default_factory=PartialArgs)
    stream: SurfaceStream | None = None
    pending_spec: str = ""
    dirty: bool = False
    last_emit: float = 0.0
    fmt_default: SpecFormat = "express"
    done: bool = False
    retrying: bool = False
    attempt: int = 1


class A2uiStreamTransformer:
    """Stateful per-run transformer: ``process(event)`` -> extra events to emit."""

    def __init__(
        self,
        *,
        fmt: SpecFormat = "express",
        min_interval_s: float | None = None,
        max_attempts: int = MAX_ATTEMPTS,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.fmt = fmt
        self.min_interval_s = (
            MIN_INTERVAL_S if min_interval_s is None else min_interval_s
        )
        self.max_attempts = max_attempts
        self._clock = clock
        self._calls: dict[str, _Call] = {}
        self._retried: list[_Call] = []
        self._attempts = 0

    def process(self, event: BaseEvent) -> list[BaseEvent]:
        """Events to emit after ``event`` (which is always passed through)."""
        if (
            isinstance(event, ToolCallStartEvent)
            and event.tool_call_name == RENDER_TOOL
        ):
            return self._start(event)
        if isinstance(event, ToolCallArgsEvent) and event.tool_call_id in self._calls:
            return self._args(self._calls[event.tool_call_id], event.delta)
        if isinstance(event, ToolCallResultEvent) and event.tool_call_id in self._calls:
            return self._result(self._calls[event.tool_call_id], event.content)
        if event.type == EventType.RUN_ERROR or isinstance(event, RunErrorEvent):
            return self._fail_open("The interface could not be generated.")
        if isinstance(event, RunFinishedEvent):
            return self._fail_open("The interface did not finish.")
        return []

    # -- handlers ---------------------------------------------------------------

    def _start(self, event: ToolCallStartEvent) -> list[BaseEvent]:
        call = _Call(
            event.tool_call_id, message_id_for(event.tool_call_id), fmt_default=self.fmt
        )
        call.last_emit = self._clock()
        self._calls[event.tool_call_id] = call
        self._attempts += 1
        call.attempt = self._attempts
        out: list[BaseEvent] = [self._lifecycle(call, status="building")]
        out.extend(self._supersede_retried())
        return out

    def _args(self, call: _Call, delta: str) -> list[BaseEvent]:
        text = call.args.feed(delta)
        if call.stream is None:
            call.pending_spec += text
            call.stream = self._open_stream(call)
            if call.stream is None:
                return []
            text, call.pending_spec = call.pending_spec, ""
        if text:
            result = call.stream.feed(text)
            call.dirty = call.dirty or result.changed
        return self._maybe_emit(call, force=call.args.spec_done)

    def _open_stream(self, call: _Call) -> SurfaceStream | None:
        args = call.args
        if not call.pending_spec or args.surface_id is None:
            return None
        catalog_id = args.catalog_id or (
            None if not args.spec_done else APPKIT_MANTINE_CATALOG_ID
        )
        if catalog_id is None:
            return None
        try:
            catalog = get_catalog(catalog_id)
        except ValueError:
            logger.debug("Unknown catalog in streamed args: %s", catalog_id)
            call.done = True
            return None
        return SurfaceStream(
            args.surface_id,
            [catalog],
            catalog_id=catalog_id,
            fmt=detect_format(call.pending_spec, call.fmt_default),
        )

    def _maybe_emit(self, call: _Call, *, force: bool) -> list[BaseEvent]:
        stream = call.stream
        if stream is None or not call.dirty:
            return []
        now = self._clock()
        if not force and now - call.last_emit < self.min_interval_s:
            return []
        ops = stream.snapshot()
        if not ops:
            return []
        call.dirty = False
        call.last_emit = now
        return [self._snapshot(call, {A2UI_OPERATIONS_KEY: ops})]

    def _result(self, call: _Call, content: str) -> list[BaseEvent]:
        out: list[BaseEvent] = []
        if call.stream is not None and call.dirty:
            out.extend(self._maybe_emit(call, force=True))
        call.done = True
        if f'"{STATUS_RENDERED}"' in content:
            return out
        call.retrying = True
        self._retried.append(call)
        out.append(
            self._lifecycle(
                call,
                status="retrying",
                attempt=min(call.attempt + 1, self.max_attempts),
                maxAttempts=self.max_attempts,
            )
        )
        return out

    def _supersede_retried(self) -> list[BaseEvent]:
        """A new attempt started: blank the earlier failed cards."""
        out = [self._snapshot(c, {A2UI_OPERATIONS_KEY: []}) for c in self._retried]
        for call in self._retried:
            call.retrying = False
        self._retried.clear()
        return out

    def _fail_open(self, error: str) -> list[BaseEvent]:
        out: list[BaseEvent] = []
        for call in self._calls.values():
            if call.retrying or not call.done:
                out.append(self._lifecycle(call, status="failed", error=error))
                call.retrying = False
                call.done = True
        return out

    # -- event builders -----------------------------------------------------------

    @staticmethod
    def _snapshot(call: _Call, content: dict[str, Any]) -> ActivitySnapshotEvent:
        return ActivitySnapshotEvent(
            message_id=call.message_id,
            activity_type=A2UI_ACTIVITY_TYPE,
            content=content,
            replace=True,
        )

    def _lifecycle(self, call: _Call, **content: Any) -> ActivitySnapshotEvent:
        return self._snapshot(call, content)

    async def wrap(self, events: AsyncIterator[BaseEvent]) -> AsyncIterator[BaseEvent]:
        """Pass ``events`` through, adding the progressive snapshots."""
        async for event in events:
            extras = self.process(event)
            terminal = isinstance(event, RunFinishedEvent | RunErrorEvent)
            if not terminal:
                yield event
            for extra in extras:
                yield extra
            if terminal:
                yield event
