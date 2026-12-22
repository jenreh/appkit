"""FastAPI router implementing the CopilotKit runtime wire contract (SSE mode).

Routes (below ``prefix``), as served by ``@copilotkit/runtime`` 1.91:

- ``GET /info``: discovery document
- ``POST /agent/{agent_id}/run``: AG-UI ``RunAgentInput`` in, AG-UI SSE out
- ``POST /agent/{agent_id}/connect``: the stored thread (with a
  ``conversation_store``) as one ``MESSAGES_SNAPSHOT`` and a re-stream of its
  active run; an empty stream when there is neither
- ``POST /agent/{agent_id}/stop/{thread_id}``: cancel the thread's active run
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from typing import Any

from ag_ui.core import RunAgentInput
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic_ai.conversation_store import ConversationStore

from appkit_auth.fastapi import RequiredSession, require_role
from appkit_auth.users import User
from appkit_copilotkit.backend.runtime.a2ui_run import inject_user_action
from appkit_copilotkit.backend.runtime.activity import ThreadActivity
from appkit_copilotkit.backend.runtime.adapter import ChatAdapter
from appkit_copilotkit.backend.runtime.agent_run import AgentRun
from appkit_copilotkit.backend.runtime.direct_answers import (
    answer_frames,
    is_mcp_app_call,
    mcp_app_result,
    surface_action,
)
from appkit_copilotkit.backend.runtime.history import (
    asked_messages,
    history_frames,
    history_scope,
    rejoin_frames,
)
from appkit_copilotkit.backend.runtime.info import build_runtime_info
from appkit_copilotkit.backend.runtime.registry import AgentRegistration, AgentRegistry
from appkit_copilotkit.backend.runtime.run_tracker import (
    ActiveRun,
    RunTracker,
    ThreadAccessDeniedError,
)
from appkit_copilotkit.backend.runtime.setup import agent_registry
from appkit_copilotkit.configuration import copilotkit_config

logger = logging.getLogger(__name__)

SSE_CONTENT_TYPE = "text/event-stream"
# Each chat that mounts asks for the agents first. The answer depends on the
# session, hence `Vary`, and is short-lived, because a new release may add some.
INFO_HEADERS = {"Cache-Control": "private, max-age=60", "Vary": "Cookie"}
SSE_HEADERS = {"Cache-Control": "no-cache", "Connection": "keep-alive"}


def _agent_not_found(agent_id: str) -> JSONResponse:
    return JSONResponse(
        status_code=404,
        content={
            "error": "Agent not found",
            "message": f"Agent '{agent_id}' does not exist",
        },
    )


def _thread_denied() -> JSONResponse:
    return JSONResponse(
        status_code=403,
        content={"error": "Forbidden", "message": "Thread access denied"},
    )


async def _empty_stream() -> AsyncIterator[str]:
    return
    yield  # pragma: no cover


def _sse(stream: AsyncIterator[str]) -> StreamingResponse:
    return StreamingResponse(stream, media_type=SSE_CONTENT_TYPE, headers=SSE_HEADERS)


def _text(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


async def _ids_from_body(request: Request) -> tuple[str | None, str | None]:
    """``threadId`` and ``runId`` of a request body; ``None`` when missing."""
    try:
        body = await request.json()
    except ValueError:
        return None, None
    if not isinstance(body, dict):
        return None, None
    return _text(body.get("threadId")), _text(body.get("runId"))


async def _produce(
    active: ActiveRun, agent_run: AgentRun, on_done: Callable[[], None]
) -> None:
    """Drive the agent run and publish its frames, independent of clients."""
    try:
        async for frame in agent_run.frames():
            active.publish(frame)
        # Saving can take seconds. The thread stays active until it is done, so
        # that the next run waits for it.
        active.close()
        await agent_run.settle()
    except Exception:
        logger.exception("CopilotKit agent run failed")
    finally:
        on_done()


@dataclass(frozen=True)
class _ThreadRuns:
    """Runs of all threads, and what a chat that opens a thread gets to see."""

    tracker: RunTracker
    activity: ThreadActivity
    store: ConversationStore | None
    keep_alive_s: float | None

    async def answer(
        self, agent: AgentRegistration, adapter: ChatAdapter, user: User
    ) -> AsyncIterator[str]:
        """The frames that answer a run request.

        Raises:
            ThreadAccessDeniedError: If the thread belongs to another user.
        """
        direct = await self._direct_answer(agent, adapter.run_input, user)
        return direct if direct is not None else self._start(agent, adapter, user)

    async def _direct_answer(
        self, agent: AgentRegistration, run_input: RunAgentInput, user: User
    ) -> AsyncIterator[str] | None:
        """The answer of a server to its own page or surface, if it is one."""
        props, thread_id = run_input.forwarded_props, run_input.thread_id
        if is_mcp_app_call(props):
            # Not a run of its own: an active run of the thread goes on.
            self.tracker.check_access(thread_id, user.user_id)
            result = mcp_app_result(agent.mcp_app_handler, user, run_input)
            return answer_frames(run_input, result)
        action = surface_action(props)
        if action is None or agent.surface_action_handler is None:
            return None
        self.tracker.check_access(thread_id, user.user_id)
        if self.tracker.active(thread_id) is not None:
            raise HTTPException(409, "The thread is busy")
        answer = await agent.surface_action_handler(user, thread_id, action)
        return None if answer is None else answer_frames(run_input, answer)

    def _start(
        self, agent: AgentRegistration, adapter: ChatAdapter, user: User
    ) -> AsyncIterator[str]:
        """Run ``agent`` in the background and follow its frames."""
        run_input = adapter.run_input
        thread_id = run_input.thread_id
        replaced = self.tracker.active(thread_id)
        active = self.tracker.start(thread_id, user.user_id)
        # Before an action is added, which is not a question of the user.
        running = self.activity.start(user.user_id, run_input)
        if agent.a2ui:
            inject_user_action(run_input)
        logger.debug("Run agent=%s thread=%s", agent.agent_id, thread_id)
        agent_run = AgentRun(
            agent,
            adapter,
            user,
            active.token,
            self.store,
            replaces=replaced.task if replaced is not None else None,
        )

        def finish() -> None:
            self.activity.finish(user.user_id, running, failed=agent_run.failed)
            self.tracker.finish(thread_id, active)

        # Subscribe before the producer starts so no frame is missed.
        stream = active.stream(replay=True, keep_alive_s=self.keep_alive_s)
        active.task = asyncio.create_task(_produce(active, agent_run, finish))
        return stream

    async def restore(
        self, thread_id: str, run_id: str | None, user_id: int
    ) -> AsyncIterator[str]:
        """The stored thread, and its active run if there is one."""
        # Before loading: a run that ends meanwhile still replays in full.
        active = self.tracker.active(thread_id)
        replay = (
            active.stream(replay=True, keep_alive_s=self.keep_alive_s)
            if active is not None and active.replayable
            else None
        )
        if self.store is None:
            return replay or _empty_stream()
        running = self.activity.find(user_id, thread_id)
        stored = await self.store.load(thread_id, scope=history_scope(user_id))
        shown = asked_messages(
            stored.messages if stored is not None else [],
            running.question if running is not None else None,
        )
        if replay is not None:
            return rejoin_frames(replay, shown)
        if not shown:
            return _empty_stream()
        return history_frames(shown, thread_id, run_id)


def create_copilotkit_router(  # noqa: PLR0913
    registry: AgentRegistry | None = None,
    prefix: str | None = None,
    tracker: RunTracker | None = None,
    keep_alive_s: float | None = None,
    conversation_store: ConversationStore | None = None,
    activity: ThreadActivity | None = None,
    required_role: str | None = None,
) -> APIRouter:
    """Build the runtime router; unset arguments come from ``CopilotKitConfig``.

    With a ``conversation_store`` the server holds each thread's history
    (scoped to the user): runs continue the stored thread and ``connect``
    restores it, so a remounted or reloaded chat shows it again.

    ``activity`` learns which threads run, for a page that lists them.
    ``required_role`` closes all routes to users without that role.
    """
    config = copilotkit_config()
    agents = registry if registry is not None else agent_registry()
    runs = _ThreadRuns(
        tracker or RunTracker(),
        activity or ThreadActivity(),
        conversation_store,
        config.keep_alive_s if keep_alive_s is None else keep_alive_s,
    )
    router = APIRouter(
        prefix=prefix or config.prefix,
        tags=["copilotkit"],
        dependencies=[Depends(require_role(required_role))] if required_role else [],
    )

    @router.get("/info")
    async def info(
        user: RequiredSession,  # noqa: ARG001
        response: Response,
    ) -> dict[str, Any]:
        response.headers.update(INFO_HEADERS)
        return build_runtime_info(agents)

    @router.post("/agent/{agent_id}/run")
    async def run(agent_id: str, request: Request, user: RequiredSession) -> Response:
        agent = agents.get(agent_id)
        if agent is None:
            return _agent_not_found(agent_id)
        adapter = await ChatAdapter.from_request(
            request,
            agent=agent.agent,
            conversation_store=conversation_store,
            conversation_scope=(
                history_scope(user.user_id) if conversation_store else None
            ),
        )
        try:
            return _sse(await runs.answer(agent, adapter, user))
        except ThreadAccessDeniedError:
            logger.warning("Run on foreign thread denied: user_id=%s", user.user_id)
            return _thread_denied()

    @router.post("/agent/{agent_id}/connect")
    async def connect(
        agent_id: str, request: Request, user: RequiredSession
    ) -> Response:
        if agents.get(agent_id) is None:
            return _agent_not_found(agent_id)
        thread_id, run_id = await _ids_from_body(request)
        if thread_id is None:
            return _sse(_empty_stream())
        try:
            runs.tracker.check_access(thread_id, user.user_id)
        except ThreadAccessDeniedError:
            return _thread_denied()
        return _sse(await runs.restore(thread_id, run_id, user.user_id))

    @router.post("/agent/{agent_id}/stop/{thread_id}")
    async def stop(agent_id: str, thread_id: str, user: RequiredSession) -> Response:
        if agents.get(agent_id) is None:
            return _agent_not_found(agent_id)
        try:
            stopped = runs.tracker.stop(thread_id, user.user_id)
        except ThreadAccessDeniedError:
            return _thread_denied()
        return JSONResponse({"stopped": stopped})

    return router
