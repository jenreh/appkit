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

from ag_ui.core import MessagesSnapshotEvent, RunFinishedEvent, RunStartedEvent
from ag_ui.encoder import EventEncoder
from pydantic_ai.conversation_store import ConversationStore
from pydantic_ai.ui.ag_ui import AGUIAdapter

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
    logger.debug("Restore thread=%s messages=%d", thread_id, len(messages))
    return _frames(thread_id, run_id or str(uuid4()), messages)


async def _frames(thread_id: str, run_id: str, messages: list) -> AsyncIterator[str]:
    encoder = EventEncoder()
    yield encoder.encode(RunStartedEvent(threadId=thread_id, runId=run_id))
    yield encoder.encode(MessagesSnapshotEvent(messages=messages))
    yield encoder.encode(RunFinishedEvent(threadId=thread_id, runId=run_id))
