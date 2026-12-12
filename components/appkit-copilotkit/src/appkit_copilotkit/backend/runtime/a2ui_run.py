"""Per-run A2UI handling: user-action injection and context dedup.

CopilotKit sends a user's click on an A2UI surface as
``RunAgentInput.forwardedProps.a2uiAction.userAction``. Like the TS
middleware, the runtime turns it into one hidden user message (idempotent per
run id) so the agent can react. The browser's own copy of the A2UI schema and
guidelines is dropped from the context: the server prompt is the source.
"""

import json
import logging
from collections.abc import Iterable, Sequence
from typing import Any

from ag_ui.core import Context, RunAgentInput, UserMessage

from appkit_a2ui.actions import (
    action_message_ids,
    format_action_message,
    is_action_message_name,
    parse_action,
)
from appkit_a2ui.constants import A2UI_ACTION_MESSAGE_PREFIX
from appkit_copilotkit.a2ui_surfaces import RENDER_TOOL

logger = logging.getLogger(__name__)

#: Frontend context entries that duplicate the server's A2UI prompt.
DROPPED_CONTEXT_DESCRIPTIONS = frozenset(
    {
        "A2UI Component Schema — available components for generating UI surfaces. "
        "Use these component names and properties when creating A2UI operations.",
        "A2UI generation guidelines — protocol rules, tool arguments, path rules, "
        "data model format, and form/two-way-binding instructions.",
        "A2UI design guidelines — visual design rules, component hierarchy tips, "
        "and action handler patterns.",
    }
)


def filter_context(context: Sequence[Context], *, a2ui: bool) -> list[Context]:
    """Drop the browser's A2UI schema/guideline entries for A2UI agents."""
    if not a2ui:
        return list(context)
    return [c for c in context if c.description not in DROPPED_CONTEXT_DESCRIPTIONS]


def rendered_surface_ids(run_input: RunAgentInput) -> set[str]:
    """Surface ids the thread's assistant rendered, from its tool calls."""
    ids: set[str] = set()
    for message in run_input.messages:
        for call in getattr(message, "tool_calls", None) or []:
            if call.function.name != RENDER_TOOL:
                continue
            ids.update(_surface_arg(call.function.arguments))
    return ids


def _surface_arg(arguments: str) -> Iterable[str]:
    try:
        args = json.loads(arguments)
    except ValueError:
        return ()
    sid = args.get("surface_id") if isinstance(args, dict) else None
    return (sid,) if isinstance(sid, str) else ()


def inject_user_action(run_input: RunAgentInput) -> bool:
    """Append the hidden action message; returns whether one was added.

    Idempotent per ``run_id``; an action for a surface this thread never
    rendered is logged and ignored.
    """
    props: Any = run_input.forwarded_props
    raw = props.get("a2uiAction") if isinstance(props, dict) else None
    user_action = raw.get("userAction") if isinstance(raw, dict) else None
    if user_action is None:
        return False
    try:
        action = parse_action(user_action)
    except ValueError as exc:
        logger.warning("Ignoring invalid A2UI action: %s", exc)
        return False
    if action.surface_id not in rendered_surface_ids(run_input):
        logger.warning(
            "Ignoring A2UI action for unknown surface: %s", action.surface_id
        )
        return False
    message_id, name = action_message_ids(run_input.run_id)
    if any(
        m.role == "user" and (m.id == message_id or getattr(m, "name", None) == name)
        for m in run_input.messages
    ):
        return False
    run_input.messages.append(
        UserMessage(
            id=message_id, role="user", name=name, content=format_action_message(action)
        )
    )
    logger.debug(
        "Injected A2UI action %s for surface %s", action.name, action.surface_id
    )
    return True


def is_hidden_action_message(message: Any) -> bool:
    """True for the injected action message (also by content once ``name`` is lost)."""
    if is_action_message_name(getattr(message, "name", None)):
        return True
    content = getattr(message, "content", None)
    return (
        getattr(message, "role", "") == "user"
        and isinstance(content, str)
        and content.startswith(A2UI_ACTION_MESSAGE_PREFIX)
    )


__all__ = [
    "DROPPED_CONTEXT_DESCRIPTIONS",
    "filter_context",
    "inject_user_action",
    "is_hidden_action_message",
    "rendered_surface_ids",
]
