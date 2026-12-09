"""Settle pending frontend tool calls from Reflex event handlers.

The wrapper keeps one promise per ``tool_call_id`` in
``window.__appkitCopilotkit``. A handler for ``on_tool_call`` finishes the
call by returning (or yielding) the event built here.
"""

import json
import time
from typing import Any

import reflex as rx
from reflex.event import EventSpec
from reflex.vars.base import LiteralVar
from reflex.vars.function import FunctionStringVar

_RESOLVE = FunctionStringVar.create("window.__appkitCopilotkit.resolve")
_REJECT = FunctionStringVar.create("window.__appkitCopilotkit.reject")

DEFAULT_CLOCK_TOLERANCE_MS = 5000


def tool_call_expired(
    deadline_ms: float | None,
    *,
    now_ms: float | None = None,
    tolerance_ms: float = DEFAULT_CLOCK_TOLERANCE_MS,
) -> bool:
    """Whether the browser already gave up on a frontend tool call.

    ``deadline_ms`` is the browser's epoch-millisecond deadline sent with
    ``on_tool_call``. ``tolerance_ms`` absorbs clock skew between browser and
    server; a call is only treated as expired once it is clearly late. A
    missing deadline never counts as expired.
    """
    if deadline_ms is None:
        return False
    now = time.time() * 1000 if now_ms is None else now_ms
    return now > float(deadline_ms) + tolerance_ms


def _as_result(result: Any) -> str:
    return result if isinstance(result, str) else json.dumps(result, default=str)


def resolve_tool_call(tool_call_id: str, result: Any) -> EventSpec:
    """Complete a frontend tool call; non-string results are sent as JSON."""
    return rx.call_function(
        _RESOLVE.call(
            LiteralVar.create(tool_call_id), LiteralVar.create(_as_result(result))
        )
    )


def reject_tool_call(tool_call_id: str, error: str) -> EventSpec:
    """Fail a frontend tool call; the agent receives ``Error: <error>``."""
    return rx.call_function(
        _REJECT.call(LiteralVar.create(tool_call_id), LiteralVar.create(error))
    )
