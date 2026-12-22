"""Requests of the browser that are answered without asking the model.

CopilotKit sends the calls of an MCP App page and clicks on an A2UI surface as
run requests with ``forwardedProps``. When their target is a server, the answer
is a run that carries only the server's reply.
"""

import logging
from collections.abc import AsyncIterator, Awaitable
from typing import Any
from uuid import uuid4

from ag_ui.core import (
    ActivitySnapshotEvent,
    BaseEvent,
    RunAgentInput,
    RunErrorEvent,
    RunFinishedEvent,
    RunStartedEvent,
)
from ag_ui.encoder import EventEncoder

from appkit_a2ui.actions import A2uiAction, parse_action
from appkit_auth.users import User
from appkit_copilotkit_assistant.runtime.adapter import RUN_FAILED, RUN_FAILED_MESSAGE
from appkit_copilotkit_assistant.runtime.options import (
    McpAppHandler,
    McpAppRequest,
    RunRejectedError,
)

logger = logging.getLogger(__name__)

MCP_REQUEST_PROP = "__proxiedMCPRequest"
MCP_APP_METHODS = frozenset({"resources/read", "tools/call"})


def is_mcp_app_call(forwarded_props: Any) -> bool:
    """Whether a run request is a proxied request of an MCP App page."""
    return isinstance(forwarded_props, dict) and MCP_REQUEST_PROP in forwarded_props


def surface_action(forwarded_props: Any) -> A2uiAction | None:
    """The click on an A2UI surface that a run request carries."""
    props = forwarded_props if isinstance(forwarded_props, dict) else {}
    action = props.get("a2uiAction")
    if not isinstance(action, dict) or "userAction" not in action:
        return None
    try:
        return parse_action(action["userAction"])
    except ValueError:
        logger.warning("Ignoring an invalid A2UI action")
        return None


def _parse_mcp_request(thread_id: str, raw: Any) -> McpAppRequest | None:
    if not isinstance(raw, dict) or raw.get("method") not in MCP_APP_METHODS:
        return None
    server_id, params = raw.get("serverId"), raw.get("params") or {}
    if not isinstance(server_id, str) or not isinstance(params, dict):
        return None
    return McpAppRequest(thread_id, server_id, raw["method"], params)


async def mcp_app_result(
    handler: McpAppHandler | None, user: User, run_input: RunAgentInput
) -> dict[str, Any]:
    """The server's answer to an MCP App page."""
    request = _parse_mcp_request(
        run_input.thread_id, run_input.forwarded_props[MCP_REQUEST_PROP]
    )
    if handler is None or request is None:
        raise RunRejectedError("mcp_request_invalid", "Unsupported request")
    return await handler(user, request)


async def answer_frames(
    run_input: RunAgentInput, answer: Awaitable[ActivitySnapshotEvent | dict[str, Any]]
) -> AsyncIterator[str]:
    """A run that carries ``answer``: a new surface state or a plain result."""
    encoder = EventEncoder()
    thread_id, run_id = run_input.thread_id, run_input.run_id or str(uuid4())
    yield encoder.encode(RunStartedEvent(thread_id=thread_id, run_id=run_id))
    last: BaseEvent
    try:
        reply = await answer
    except RunRejectedError as exc:
        last = RunErrorEvent(code=exc.code, message=str(exc))
    except Exception:
        logger.exception("Direct answer failed: thread=%s", thread_id)
        last = RunErrorEvent(code=RUN_FAILED, message=RUN_FAILED_MESSAGE)
    else:
        last = RunFinishedEvent(thread_id=thread_id, run_id=run_id)
        if isinstance(reply, BaseEvent):
            yield encoder.encode(reply)
        else:
            last.result = reply
    yield encoder.encode(last)
