"""Clicks on the surfaces of MCP servers go to the server, not to the model."""

import json
import logging
from collections.abc import Awaitable
from dataclasses import dataclass
from typing import Any

from ag_ui.core import ActivitySnapshotEvent
from pydantic_ai.conversation import Conversation
from pydantic_ai.conversation_store import ConversationConflict
from pydantic_ai.messages import ToolReturnPart

from appkit_a2ui.actions import A2uiAction
from appkit_a2ui.constants import (
    A2UI_MIME_TYPE,
    A2UI_OPERATIONS_KEY,
    MCP_ACTION_TOOL,
    MCP_EXTENSION_ID,
)
from appkit_auth.users import User
from appkit_copilotkit.backend.runtime.chat_history import (
    SURFACE_SOURCE_KEY,
    is_server_surface,
    tool_returns,
    tool_surface,
)
from appkit_copilotkit_assistant.chat.mcp.access import selected_servers
from appkit_copilotkit_assistant.chat.mcp.templates import (
    Operations,
    checked,
    with_surface_id,
)
from appkit_copilotkit_assistant.chat.mcp.toolset import connect
from appkit_copilotkit_assistant.chat.threads import AssistantThreads
from appkit_copilotkit_assistant.runtime import RunRejectedError

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _Shown:
    """A surface in a stored thread and the tool result that holds it."""

    snapshot: ActivitySnapshotEvent
    part: ToolReturnPart

    @property
    def operations(self) -> Operations:
        return self.snapshot.content[A2UI_OPERATIONS_KEY]

    def shows(self, surface_id: str) -> bool:
        return any(
            isinstance(body, dict) and body.get("surfaceId") == surface_id
            for operation in self.operations
            for body in operation.values()
        )


def _find(conversation: Conversation, surface_id: str) -> _Shown | None:
    for part in tool_returns(conversation.messages):
        snapshot = tool_surface(part)
        if snapshot is None or not is_server_surface(snapshot):
            continue
        shown = _Shown(snapshot, part)
        if shown.shows(surface_id):
            return shown
    return None


def _replied_operations(result: dict[str, Any]) -> Operations:
    """The A2UI messages in a wire format ``CallToolResult``."""
    meta = (result.get("_meta") or {}).get(MCP_EXTENSION_ID) or {}
    operations: Operations = []
    for item in result.get("content") or []:
        resource = item.get("resource") or {}
        if resource.get("mimeType") == A2UI_MIME_TYPE and "text" in resource:
            operations.extend(json.loads(resource["text"]))
    return [*operations, *(meta.get("messages") or [])]


@dataclass(frozen=True)
class ServerSurfaces:
    """Finds the server of a surface and shows what it replies."""

    threads: AssistantThreads

    async def __call__(
        self, user: User, thread_id: str, action: A2uiAction
    ) -> Awaitable[ActivitySnapshotEvent] | None:
        """The pending answer, or ``None`` if no server drew the surface."""
        conversation = await self.threads.load(user.user_id, thread_id)
        shown = _find(conversation, action.surface_id) if conversation else None
        if conversation is None or shown is None:
            return None
        return self._answer(user, conversation, shown, action)

    async def _answer(
        self,
        user: User,
        conversation: Conversation,
        shown: _Shown,
        action: A2uiAction,
    ) -> ActivitySnapshotEvent:
        source = shown.snapshot.content[SURFACE_SOURCE_KEY]
        servers = await selected_servers(user, [source["server_id"]])
        if not servers:
            raise RunRejectedError("mcp_server_unavailable", "Server not available")
        original = action.model_copy(update={"surface_id": source["surface_id"]})
        toolset = await connect(servers[0], user.user_id)
        logger.debug("A2UI action for MCP server %s", servers[0].id)
        result = await toolset.call_tool_for_app(MCP_ACTION_TOOL, original.wire())
        if result.get("isError"):
            raise RunRejectedError("mcp_action_failed", "The server reported an error")
        replied = with_surface_id(
            _replied_operations(result), source["surface_id"], action.surface_id
        )
        operations = checked([*shown.operations, *replied])
        snapshot = shown.snapshot.model_copy(
            update={
                "content": {**shown.snapshot.content, A2UI_OPERATIONS_KEY: operations}
            }
        )
        await self._keep(user, conversation, shown.part, snapshot)
        return snapshot

    async def _keep(
        self,
        user: User,
        conversation: Conversation,
        part: ToolReturnPart,
        snapshot: ActivitySnapshotEvent,
    ) -> None:
        """Store the new state, so that a reload shows it."""
        part.metadata = [snapshot.model_dump(mode="json", by_alias=True)]
        try:
            await self.threads.rewrite(
                user.user_id, conversation, conversation.messages
            )
        except ConversationConflict:
            logger.info("Surface state not stored: a run changed the thread")
