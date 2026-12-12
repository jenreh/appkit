"""Thread history held on the server, sent back when a chat connects.

With a pydantic-ai ``ConversationStore`` the AG-UI adapter loads each thread
before a run and saves what the run added (scoped to the user). ``connect``
then answers a remounted or reloaded chat with the stored messages as one
``MESSAGES_SNAPSHOT``, so earlier answers, tool calls and their cards show
again.
"""

import logging
from collections.abc import AsyncIterator
from uuid import uuid4

from ag_ui.core import (
    ActivityMessage,
    MessagesSnapshotEvent,
    RunFinishedEvent,
    RunStartedEvent,
)
from ag_ui.encoder import EventEncoder
from pydantic_ai.conversation_store import ConversationStore
from pydantic_ai.ui.ag_ui import AGUIAdapter

from appkit_a2ui.constants import A2UI_ACTIVITY_TYPE, A2UI_OPERATIONS_KEY
from appkit_copilotkit.a2ui_surfaces import SurfaceRecord, replay_surfaces
from appkit_copilotkit.backend.runtime.a2ui_run import is_hidden_action_message

logger = logging.getLogger(__name__)


def history_scope(user_id: int) -> str:
    """The store scope of a user's threads."""
    return f"user:{user_id}"


async def load_history_stream(
    store: ConversationStore, thread_id: str, user_id: int, run_id: str | None = None
) -> AsyncIterator[str] | None:
    """SSE frames that restore a stored thread, ``None`` if there is none."""
    conversation = await store.load(thread_id, scope=history_scope(user_id))
    if conversation is None or not conversation.messages:
        return None
    messages = AGUIAdapter.dump_messages(conversation.messages)
    messages = _with_a2ui_surfaces(messages, conversation.messages)
    logger.debug("Restore thread=%s messages=%d", thread_id, len(messages))
    return _frames(thread_id, run_id or str(uuid4()), messages)


def _with_a2ui_surfaces(messages: list, model_messages: list) -> list:
    """Hide injected A2UI action messages; add one activity per live surface.

    ``dump_messages`` does not rebuild ``a2ui-surface`` activities, so they are
    replayed from the persisted ``render_a2ui`` / ``update_a2ui_data`` calls.
    """
    surfaces = replay_surfaces(model_messages)
    out = [m for m in messages if not is_hidden_action_message(m)]
    if not surfaces:
        return out
    by_call = {r.tool_call_id: r for r in surfaces.values()}
    merged: list = []
    for message in out:
        merged.append(message)
        call_id = getattr(message, "tool_call_id", None)
        record = (
            by_call.get(call_id) if getattr(message, "role", "") == "tool" else None
        )
        if record is not None:
            merged.append(_activity(record))
    placed = {getattr(m, "id", None) for m in merged}
    # Surfaces re-rendered or updated later live under their first render call.
    merged.extend(_activity(r) for r in surfaces.values() if r.message_id not in placed)
    return merged


def _activity(record: SurfaceRecord) -> ActivityMessage:
    return ActivityMessage(
        id=record.message_id,
        activity_type=A2UI_ACTIVITY_TYPE,
        content={A2UI_OPERATIONS_KEY: record.ops},
    )


async def _frames(thread_id: str, run_id: str, messages: list) -> AsyncIterator[str]:
    encoder = EventEncoder()
    yield encoder.encode(RunStartedEvent(threadId=thread_id, runId=run_id))
    yield encoder.encode(MessagesSnapshotEvent(messages=messages))
    yield encoder.encode(RunFinishedEvent(threadId=thread_id, runId=run_id))
