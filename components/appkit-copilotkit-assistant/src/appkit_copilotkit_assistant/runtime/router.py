"""Chat routes: the CopilotKit runtime with its own ``run`` and ``connect``.

``run`` resolves options per run, keeps unfinished answers and answers MCP App
pages and surfaces. ``connect`` also restores the surfaces of MCP servers.
``info`` and ``stop`` are served by ``appkit-copilotkit``.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel
from pydantic_ai.conversation_store import ConversationStore

from appkit_auth.fastapi import RequiredSession, require_role
from appkit_copilotkit.backend.runtime import (
    ActiveRun,
    AgentRegistry,
    RunTracker,
    ThreadAccessDeniedError,
    create_copilotkit_router,
    history_scope,
)
from appkit_copilotkit.backend.runtime.a2ui_run import inject_user_action
from appkit_copilotkit.backend.runtime.router import SSE_CONTENT_TYPE, SSE_HEADERS
from appkit_copilotkit.configuration import copilotkit_config
from appkit_copilotkit_assistant.runtime.activity import ThreadActivity
from appkit_copilotkit_assistant.runtime.adapter import ChatAdapter
from appkit_copilotkit_assistant.runtime.agent_run import AgentRun
from appkit_copilotkit_assistant.runtime.direct_answers import (
    answer_frames,
    is_mcp_app_call,
    mcp_app_result,
    surface_action,
)
from appkit_copilotkit_assistant.runtime.history import (
    asked_messages,
    history_frames,
    rejoin_frames,
)
from appkit_copilotkit_assistant.runtime.options import ChatAgent

logger = logging.getLogger(__name__)

# A chat that comes back to a longer answer sees it only when it is complete.
MAX_REPLAY_FRAMES = 50_000


def _sse(stream: AsyncIterator[str]) -> StreamingResponse:
    return StreamingResponse(stream, media_type=SSE_CONTENT_TYPE, headers=SSE_HEADERS)


async def _nothing() -> AsyncIterator[str]:
    return
    yield  # pragma: no cover


class ConnectRequest(BaseModel):
    """A chat that opens a thread."""

    model_config = ConfigDict(alias_generator=to_camel)

    thread_id: str
    run_id: str | None = None


async def _produce(
    active: ActiveRun, frames: AsyncIterator[str], done: Callable[[], None]
) -> None:
    """Publish the run's frames, whether or not a client still listens."""
    try:
        async for frame in frames:
            active.publish(frame)
    except Exception:
        logger.exception("Assistant run failed")
    finally:
        done()


async def _thread_frames(
    request: ConnectRequest,
    user_id: int,
    store: ConversationStore,
    runs: RunTracker,
    threads: ThreadActivity,
    keep_alive_s: float | None,
) -> AsyncIterator[str]:
    """What a chat needs to show the thread, and to follow its active run."""
    thread_id = request.thread_id
    # Before loading: a run that ends meanwhile still replays in full.
    active = runs.active(thread_id)
    running = threads.find(user_id, thread_id)
    stored = await store.load(thread_id, scope=history_scope(user_id))
    shown = asked_messages(
        stored.messages if stored is not None else [],
        running.question if running is not None else None,
    )
    if active is not None and active.replayable:
        replay = active.stream(replay=True, keep_alive_s=keep_alive_s)
        return rejoin_frames(replay, shown)
    if not shown:
        return _nothing()
    return history_frames(shown, thread_id, request.run_id)


def create_chat_router(
    agent: ChatAgent,
    store: ConversationStore,
    *,
    prefix: str,
    required_role: str,
    tracker: RunTracker | None = None,
    activity: ThreadActivity | None = None,
) -> APIRouter:
    """The runtime of one ``ChatAgent`` for users with ``required_role``.

    ``activity`` learns which threads run, for a page that lists them.
    """
    threads = activity or ThreadActivity()
    runs = tracker or RunTracker()
    keep_alive = copilotkit_config().keep_alive_s
    chat = APIRouter(prefix=prefix, tags=["assistant"])

    @chat.post(f"/agent/{agent.agent_id}/run")
    async def run(request: Request, user: RequiredSession) -> StreamingResponse:
        adapter = await ChatAdapter.from_request(
            request,
            agent=agent.agent,
            conversation_store=store,
            conversation_scope=history_scope(user.user_id),
        )
        run_input = adapter.run_input
        thread_id = run_input.thread_id
        try:
            if is_mcp_app_call(run_input.forwarded_props):
                # Not a run of its own: an active run of the thread goes on.
                runs.check_access(thread_id, user.user_id)
                result = mcp_app_result(agent.mcp_app_handler, user, run_input)
                return _sse(answer_frames(run_input, result))
            action = surface_action(run_input.forwarded_props)
            if action is not None and agent.surface_action_handler is not None:
                runs.check_access(thread_id, user.user_id)
                if runs.active(thread_id) is not None:
                    raise HTTPException(409, "The thread is busy")
                answer = await agent.surface_action_handler(user, thread_id, action)
                if answer is not None:
                    return _sse(answer_frames(run_input, answer))
            replaced = runs.active(thread_id)
            active = runs.start(thread_id, user.user_id)
            active.max_frames = MAX_REPLAY_FRAMES
        except ThreadAccessDeniedError as exc:
            logger.warning("Run on foreign thread denied: user_id=%s", user.user_id)
            raise HTTPException(403, "Thread access denied") from exc

        running = threads.start(user.user_id, run_input)
        if agent.a2ui:
            inject_user_action(run_input)
        logger.debug("Run agent=%s thread=%s", agent.agent_id, thread_id)
        agent_run = AgentRun(
            agent,
            adapter,
            user,
            active.token,
            store,
            replaces=replaced.task if replaced is not None else None,
        )
        # Subscribe before the producer starts so no frame is missed.
        stream = active.stream(replay=True, keep_alive_s=keep_alive)

        def finish() -> None:
            threads.finish(user.user_id, running, failed=agent_run.failed)
            runs.finish(thread_id, active)

        active.task = asyncio.create_task(_produce(active, agent_run.frames(), finish))
        return _sse(stream)

    @chat.post(f"/agent/{agent.agent_id}/connect")
    async def connect(body: ConnectRequest, user: RequiredSession) -> StreamingResponse:
        thread_id = body.thread_id
        try:
            runs.check_access(thread_id, user.user_id)
        except ThreadAccessDeniedError as exc:
            raise HTTPException(403, "Thread access denied") from exc
        return _sse(
            await _thread_frames(body, user.user_id, store, runs, threads, keep_alive)
        )

    agents = AgentRegistry()
    agents.register(agent)
    router = APIRouter(dependencies=[Depends(require_role(required_role))])
    # The first matching route wins, so ``run`` and ``connect`` must come first.
    router.include_router(chat)
    router.include_router(
        create_copilotkit_router(
            agents, prefix=prefix, tracker=runs, conversation_store=store
        )
    )
    return router
