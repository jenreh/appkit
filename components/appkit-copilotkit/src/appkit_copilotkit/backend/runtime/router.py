"""FastAPI router implementing the CopilotKit runtime wire contract (SSE mode).

Routes (below ``prefix``), as served by ``@copilotkit/runtime`` 1.91:

- ``GET /info``: discovery document
- ``POST /agent/{agent_id}/run``: AG-UI ``RunAgentInput`` in, AG-UI SSE out
- ``POST /agent/{agent_id}/connect``: re-stream of the thread's active run;
  with a ``conversation_store`` and no active run, the stored thread as one
  ``MESSAGES_SNAPSHOT`` (empty stream when there is neither)
- ``POST /agent/{agent_id}/stop/{thread_id}``: cancel the thread's active run
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable, Sequence
from typing import Any

from ag_ui.core import Context
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic_ai.conversation_store import ConversationStore
from pydantic_ai.ui.ag_ui import AGUIAdapter

from appkit_copilotkit.backend.runtime.a2ui_run import (
    filter_context,
    inject_user_action,
)
from appkit_copilotkit.backend.runtime.a2ui_stream import A2uiStreamTransformer
from appkit_copilotkit.backend.runtime.history import (
    history_scope,
    load_history_stream,
)
from appkit_copilotkit.backend.runtime.info import build_runtime_info
from appkit_copilotkit.backend.runtime.registry import AgentRegistry
from appkit_copilotkit.backend.runtime.run_tracker import (
    ActiveRun,
    RunTracker,
    ThreadAccessDeniedError,
)
from appkit_copilotkit.backend.runtime.setup import agent_registry
from appkit_copilotkit.configuration import copilotkit_config
from appkit_user.authentication.http_guard import RequiredSession

logger = logging.getLogger(__name__)

SSE_CONTENT_TYPE = "text/event-stream"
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


def context_instructions(context: Sequence[Context]) -> str | None:
    """Turn ``useAgentContext`` entries into extra instructions.

    pydantic-ai's AG-UI adapter ignores ``RunAgentInput.context``.
    """
    if not context:
        return None
    lines = [f"- {item.description}: {item.value}" for item in context]
    return "Context from the application:\n" + "\n".join(lines)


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
    run: ActiveRun, frames: AsyncIterator[str], on_done: Callable[[], None]
) -> None:
    """Drive the agent run and publish its frames, independent of clients."""
    try:
        async for frame in frames:
            run.publish(frame)
    except Exception:
        logger.exception("CopilotKit agent run failed")
    finally:
        on_done()


def create_copilotkit_router(
    registry: AgentRegistry | None = None,
    prefix: str | None = None,
    tracker: RunTracker | None = None,
    keep_alive_s: float | None = None,
    conversation_store: ConversationStore | None = None,
) -> APIRouter:
    """Build the runtime router; unset arguments come from ``CopilotKitConfig``.

    With a ``conversation_store`` the server holds each thread's history
    (scoped to the user): runs continue the stored thread and ``connect``
    restores it, so a remounted or reloaded chat shows it again.
    """
    config = copilotkit_config()
    agents = registry if registry is not None else agent_registry()
    runs = tracker or RunTracker()
    keep_alive = config.keep_alive_s if keep_alive_s is None else keep_alive_s
    router = APIRouter(prefix=prefix or config.prefix, tags=["copilotkit"])

    @router.get("/info")
    async def info(user: RequiredSession) -> dict[str, Any]:  # noqa: ARG001
        return build_runtime_info(agents)

    @router.post("/agent/{agent_id}/run")
    async def run(agent_id: str, request: Request, user: RequiredSession) -> Response:
        registration = agents.get(agent_id)
        if registration is None:
            return _agent_not_found(agent_id)

        adapter = await AGUIAdapter.from_request(
            request,
            agent=registration.agent,
            conversation_store=conversation_store,
            conversation_scope=(
                history_scope(user.user_id) if conversation_store else None
            ),
        )
        thread_id = adapter.run_input.thread_id
        if registration.a2ui:
            inject_user_action(adapter.run_input)
        try:
            active = runs.start(thread_id, user.user_id)
        except ThreadAccessDeniedError:
            logger.warning("Run on foreign thread denied: user_id=%s", user.user_id)
            return _thread_denied()

        deps = (
            registration.deps_factory(user)
            if registration.deps_factory is not None
            else None
        )
        logger.debug("Run agent=%s thread=%s", agent_id, thread_id)
        context = filter_context(adapter.run_input.context, a2ui=registration.a2ui)
        events = adapter.run_stream(
            deps=deps,
            cancellation_token=active.token,
            instructions=context_instructions(context),
        )
        if registration.a2ui:
            events = A2uiStreamTransformer(fmt=registration.a2ui_format).wrap(events)
        # Subscribe before the producer starts so no frame is missed.
        stream = active.stream(replay=True, keep_alive_s=keep_alive)
        active.task = asyncio.create_task(
            _produce(
                active,
                adapter.encode_stream(events),
                lambda: runs.finish(thread_id, active),
            )
        )
        return _sse(stream)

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
            runs.check_access(thread_id, user.user_id)
        except ThreadAccessDeniedError:
            return _thread_denied()
        active = runs.active(thread_id)
        if active is not None and active.replayable:
            logger.debug("Connect re-streams active run: thread=%s", thread_id)
            return _sse(active.stream(replay=True, keep_alive_s=keep_alive))
        if conversation_store is not None and active is None:
            history = await load_history_stream(
                conversation_store, thread_id, user.user_id, run_id
            )
            if history is not None:
                return _sse(history)
        return _sse(_empty_stream())

    @router.post("/agent/{agent_id}/stop/{thread_id}")
    async def stop(agent_id: str, thread_id: str, user: RequiredSession) -> Response:
        if agents.get(agent_id) is None:
            return _agent_not_found(agent_id)
        try:
            stopped = runs.stop(thread_id, user.user_id)
        except ThreadAccessDeniedError:
            return _thread_denied()
        return JSONResponse({"stopped": stopped})

    return router
