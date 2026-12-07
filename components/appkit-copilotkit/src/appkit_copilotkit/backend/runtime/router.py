"""FastAPI router implementing the CopilotKit runtime wire contract (SSE mode).

Routes (below ``prefix``), as served by ``@copilotkit/runtime`` 1.91:

- ``GET /info``: discovery document
- ``POST /agent/{agent_id}/run``: AG-UI ``RunAgentInput`` in, AG-UI SSE out
- ``POST /agent/{agent_id}/connect``: re-stream of the thread's active run
  (empty stream when none is running)
- ``POST /agent/{agent_id}/stop/{thread_id}``: cancel the thread's active run
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable, Sequence
from typing import Any

from ag_ui.core import Context
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from pydantic_ai.ui.ag_ui import AGUIAdapter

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


async def _thread_id_from_body(request: Request) -> str | None:
    try:
        body = await request.json()
    except ValueError:
        return None
    thread_id = body.get("threadId") if isinstance(body, dict) else None
    return thread_id if isinstance(thread_id, str) and thread_id else None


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
) -> APIRouter:
    """Build the runtime router; unset arguments come from ``CopilotKitConfig``."""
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

        adapter = await AGUIAdapter.from_request(request, agent=registration.agent)
        thread_id = adapter.run_input.thread_id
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
        events = adapter.run_stream(
            deps=deps,
            cancellation_token=active.token,
            instructions=context_instructions(adapter.run_input.context),
        )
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
        thread_id = await _thread_id_from_body(request)
        if thread_id is None:
            return _sse(_empty_stream())
        try:
            runs.check_access(thread_id, user.user_id)
        except ThreadAccessDeniedError:
            return _thread_denied()
        active = runs.active(thread_id)
        if active is None or not active.replayable:
            return _sse(_empty_stream())
        logger.debug("Connect re-streams active run: thread=%s", thread_id)
        return _sse(active.stream(replay=True, keep_alive_s=keep_alive))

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
