"""Thread history held on the server, sent back when a chat connects.

With a pydantic-ai ``ConversationStore`` the AG-UI adapter loads each thread
before a run and saves what the run added (scoped to the user). Stopped and
failed runs are stored here. ``connect`` answers a remounted or reloaded chat
with the stored messages as one ``MESSAGES_SNAPSHOT``, so earlier answers, tool
calls and their cards show again.
"""

import logging
from collections.abc import AsyncIterator, Iterable, Sequence
from uuid import uuid4

from ag_ui.core import (
    ActivityMessage,
    ActivitySnapshotEvent,
    BaseEvent,
    CustomEvent,
    Message,
    MessagesSnapshotEvent,
    RunFinishedEvent,
    RunStartedEvent,
    UserMessage,
)
from ag_ui.encoder import EventEncoder
from pydantic import ValidationError
from pydantic_ai.conversation import Conversation
from pydantic_ai.conversation_store import ConversationConflict, ConversationStore
from pydantic_ai.messages import ModelMessage, ModelRequest, ToolReturnPart
from pydantic_ai.ui.ag_ui import AGUIAdapter

from appkit_a2ui.constants import A2UI_ACTIVITY_TYPE
from appkit_copilotkit.a2ui_surfaces import replay_surfaces, surface_snapshot
from appkit_copilotkit.backend.runtime.a2ui_run import is_hidden_action_message

logger = logging.getLogger(__name__)

RESTORED_EVENT = "appkit_restored"
"""Tells the chat that these events only show a stored thread: nothing ran."""
SURFACE_SOURCE_KEY = "source"
"""Marks a surface in its content with the server that drew it."""


def history_scope(user_id: int) -> str:
    """The store scope of a user's threads."""
    return f"user:{user_id}"


async def save_unfinished(
    store: ConversationStore,
    thread_id: str,
    scope: str,
    messages: Sequence[ModelMessage],
) -> None:
    """Store the messages of a stopped or failed run.

    A conflict means that a newer save won; losing the partial answer is then
    better than failing the stream.
    """
    try:
        stored = await store.load(thread_id, scope=scope)
        conversation = Conversation(messages=list(messages), conversation_id=thread_id)
        if stored is not None:
            conversation.revision = stored.revision
            conversation.usage = stored.usage
        await store.save(conversation, scope=scope)
    except ConversationConflict:
        logger.warning("Unfinished run not saved, thread changed: %s", thread_id)
    except Exception:
        logger.exception("Saving the unfinished run failed: thread=%s", thread_id)


def tool_surface(part: ToolReturnPart) -> ActivitySnapshotEvent | None:
    """The A2UI surface a tool put into the metadata of its result."""
    events = part.metadata if isinstance(part.metadata, list) else ()
    for event in events:
        try:
            snapshot = ActivitySnapshotEvent.model_validate(
                event.model_dump() if isinstance(event, BaseEvent) else event
            )
        except ValidationError:
            continue
        if snapshot.activity_type == A2UI_ACTIVITY_TYPE:
            return snapshot
    return None


def tool_returns(messages: Iterable[ModelMessage]) -> list[ToolReturnPart]:
    return [
        part
        for message in messages
        if isinstance(message, ModelRequest)
        for part in message.parts
        if isinstance(part, ToolReturnPart)
    ]


def _live_surfaces(
    messages: Sequence[ModelMessage],
) -> dict[str, ActivitySnapshotEvent]:
    """The surfaces to show, by the tool call that first drew each."""
    drawn_by_model = replay_surfaces(messages)
    surfaces = {
        record.tool_call_id: surface_snapshot(record.message_id, record.ops)
        for record in drawn_by_model.values()
    }
    for part in tool_returns(messages):
        snapshot = tool_surface(part)
        if snapshot is not None and is_server_surface(snapshot):
            surfaces[part.tool_call_id] = snapshot
    return surfaces


def is_server_surface(snapshot: ActivitySnapshotEvent) -> bool:
    """Whether a server drew the surface, and not the model."""
    return SURFACE_SOURCE_KEY in snapshot.content


def _activity(surface: ActivitySnapshotEvent) -> ActivityMessage:
    return ActivityMessage(
        id=surface.message_id,
        activity_type=surface.activity_type,
        content=surface.content,
    )


def ui_messages(messages: Sequence[ModelMessage]) -> list[Message]:
    """The stored messages as the chat shows them, with their surfaces."""
    surfaces = _live_surfaces(messages)
    shown: list[Message] = []
    for message in AGUIAdapter.dump_messages(messages):
        if is_hidden_action_message(message):
            continue
        shown.append(message)
        if message.role != "tool":
            continue
        surface = surfaces.pop(message.tool_call_id, None)
        if surface is not None:
            shown.append(_activity(surface))
    # What is left belongs to no tool message of the thread.
    return [*shown, *map(_activity, surfaces.values())]


async def history_frames(
    messages: Sequence[Message], thread_id: str, run_id: str | None
) -> AsyncIterator[str]:
    """A run that only restores ``messages`` in the browser."""
    encoder = EventEncoder()
    run_id = run_id or str(uuid4())
    yield encoder.encode(RunStartedEvent(thread_id=thread_id, run_id=run_id))
    yield encoder.encode(CustomEvent(name=RESTORED_EVENT, value=None))
    yield encoder.encode(MessagesSnapshotEvent(messages=list(messages)))
    yield encoder.encode(RunFinishedEvent(thread_id=thread_id, run_id=run_id))


def asked_messages(
    messages: Sequence[ModelMessage], question: UserMessage | None
) -> list[Message]:
    """What the chat shows while ``question`` is being answered.

    A question that is already stored was edited or asked again. It replaces
    its turn and everything after it.
    """
    shown = ui_messages(messages)
    if question is None:
        return shown
    ids = [message.id for message in shown]
    kept = ids.index(question.id) if question.id in ids else len(shown)
    return [*shown[:kept], question]


async def rejoin_frames(
    replay: AsyncIterator[str], messages: Sequence[Message]
) -> AsyncIterator[str]:
    """The replay of a run, with the messages before its answer.

    A run streams only its answer, but a chat that opens the thread is empty.
    """
    snapshot = EventEncoder().encode(MessagesSnapshotEvent(messages=list(messages)))
    started = False
    async for frame in replay:
        yield frame
        # Comments keep the connection alive; the first event starts the run.
        if not started and frame.startswith("data:"):
            started = True
            yield snapshot
