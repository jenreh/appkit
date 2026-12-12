"""Rebuild A2UI surfaces from persisted ``render_a2ui`` / ``update_a2ui_data`` calls.

The surfaces of a thread are never stored on their own: they follow from the
tool calls in the message history, so one function serves ``update_a2ui_data``
(current operations of a surface), history replay and the action guard.
"""

import json
import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any

from ag_ui.core import ActivitySnapshotEvent
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    ToolCallPart,
    ToolReturnPart,
)

from appkit_a2ui.catalogs import get_catalog
from appkit_a2ui.constants import (
    A2UI_ACTIVITY_TYPE,
    A2UI_MESSAGE_ID_PREFIX,
    A2UI_OPERATIONS_KEY,
    APPKIT_MANTINE_CATALOG_ID,
)
from appkit_a2ui.streaming import (
    SpecFormat,
    apply_data_update,
    compile_spec,
    detect_format,
)
from appkit_a2ui.validation import A2uiSpecError

logger = logging.getLogger(__name__)

RENDER_TOOL = "render_a2ui"
UPDATE_TOOL = "update_a2ui_data"
DELETE_TOOL = "delete_a2ui_surface"
STATUS_RENDERED = "rendered"
STATUS_UPDATED = "updated"


@dataclass
class SurfaceRecord:
    """One live surface: the activity message that shows it and its operations."""

    surface_id: str
    message_id: str
    tool_call_id: str
    ops: list[dict[str, Any]] = field(default_factory=list)


def message_id_for(tool_call_id: str) -> str:
    return f"{A2UI_MESSAGE_ID_PREFIX}{tool_call_id}"


def surface_snapshot(
    message_id: str, ops: list[dict[str, Any]]
) -> ActivitySnapshotEvent:
    """The replacing ``ACTIVITY_SNAPSHOT`` CopilotKit's renderer draws."""
    return ActivitySnapshotEvent(
        message_id=message_id,
        activity_type=A2UI_ACTIVITY_TYPE,
        content={A2UI_OPERATIONS_KEY: ops},
        replace=True,
    )


def _args(part: ToolCallPart) -> dict[str, Any]:
    try:
        args = part.args_as_dict()
    except (ValueError, TypeError):
        return {}
    return args if isinstance(args, dict) else {}


def _status(part: ToolReturnPart) -> str | None:
    content = part.content
    if isinstance(content, str):
        try:
            content = json.loads(content)
        except ValueError:
            return None
    return content.get("status") if isinstance(content, dict) else None


def _successful_calls(messages: Iterable[ModelMessage]) -> set[str]:
    ok: set[str] = set()
    for message in messages:
        if not isinstance(message, ModelRequest):
            continue
        for part in message.parts:
            if isinstance(part, ToolReturnPart) and _status(part) in {
                STATUS_RENDERED,
                STATUS_UPDATED,
            }:
                ok.add(part.tool_call_id)
    return ok


def replay_surfaces(
    messages: Sequence[ModelMessage],
    *,
    default_format: SpecFormat = "express",
) -> dict[str, SurfaceRecord]:
    """The live surfaces after replaying the successful A2UI tool calls."""
    ok = _successful_calls(messages)
    surfaces: dict[str, SurfaceRecord] = {}
    for message in messages:
        if not isinstance(message, ModelResponse):
            continue
        for part in message.parts:
            if not isinstance(part, ToolCallPart) or part.tool_call_id not in ok:
                continue
            args = _args(part)
            sid = args.get("surface_id")
            if not isinstance(sid, str):
                continue
            if part.tool_name == RENDER_TOOL:
                _replay_render(surfaces, part, sid, args, default_format)
            elif part.tool_name == UPDATE_TOOL and sid in surfaces:
                record = surfaces[sid]
                record.ops = apply_data_update(
                    record.ops, sid, str(args.get("path", "/")), args.get("value")
                )
            elif part.tool_name == DELETE_TOOL:
                surfaces.pop(sid, None)
    return surfaces


def _replay_render(
    surfaces: dict[str, SurfaceRecord],
    part: ToolCallPart,
    sid: str,
    args: dict[str, Any],
    default_format: SpecFormat,
) -> None:
    spec = args.get("spec")
    if not isinstance(spec, str):
        return
    catalog_id = str(args.get("catalog_id") or APPKIT_MANTINE_CATALOG_ID)
    try:
        ops = compile_spec(
            spec,
            sid,
            [get_catalog(catalog_id)],
            catalog_id=catalog_id,
            fmt=detect_format(spec, default_format),
        )
    except (A2uiSpecError, ValueError):
        logger.debug("Skipping unreplayable surface %s", sid)
        return
    surfaces[sid] = SurfaceRecord(
        sid, message_id_for(part.tool_call_id), part.tool_call_id, ops
    )
