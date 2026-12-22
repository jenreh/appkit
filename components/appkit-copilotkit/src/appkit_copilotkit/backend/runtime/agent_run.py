"""One agent run as SSE frames: options, history, errors and outcome.

pydantic-ai stores a conversation only when its run completes. Here a stopped
run also keeps its partial answer and a failed run keeps the user's question,
so a reload shows what the user saw. Without a store nothing is kept.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from typing import Any

from ag_ui.core import BaseEvent, Context, CustomEvent, RunErrorEvent, RunStartedEvent
from pydantic_ai import CancellationToken, RunCancelled, capture_run_messages
from pydantic_ai.agent import AgentRunResult
from pydantic_ai.conversation_store import ConversationStore
from pydantic_ai.messages import ModelMessage
from pydantic_ai.ui.ag_ui import AGUIAdapter
from pydantic_ai.usage import UsageLimits

from appkit_auth.users import User
from appkit_copilotkit.backend.runtime.a2ui_run import filter_context
from appkit_copilotkit.backend.runtime.a2ui_stream import A2uiStreamTransformer
from appkit_copilotkit.backend.runtime.adapter import (
    INTERNAL_ERROR_CODES,
    RUN_FAILED,
    RUN_FAILED_MESSAGE,
)
from appkit_copilotkit.backend.runtime.history import history_scope, save_unfinished
from appkit_copilotkit.backend.runtime.options import (
    RunOptions,
    RunOutcome,
    RunRejectedError,
    RunStatus,
)
from appkit_copilotkit.backend.runtime.registry import AgentRegistration

logger = logging.getLogger(__name__)

REPLACED_RUN_TIMEOUT_S = 10
_LOGGED_ERROR_CHARS = 300
NOTICE_EVENT = "appkit_notice"


def context_instructions(context: Sequence[Context]) -> str | None:
    """Turn ``useAgentContext`` entries into extra instructions.

    pydantic-ai's AG-UI adapter ignores ``RunAgentInput.context``.
    """
    if not context:
        return None
    lines = [f"- {item.description}: {item.value}" for item in context]
    return "Context from the application:\n" + "\n".join(lines)


@dataclass(frozen=True)
class _Unfinished:
    """What a stopped or failed run leaves behind."""

    status: RunStatus
    messages: Sequence[ModelMessage]
    new_messages: Sequence[ModelMessage] = ()


@dataclass
class AgentRun:
    """Drives one run of ``agent`` for ``user``."""

    agent: AgentRegistration
    adapter: AGUIAdapter[Any, Any]
    user: User
    token: CancellationToken
    store: ConversationStore | None = None
    replaces: asyncio.Task[None] | None = None
    """The cancelled run of the same thread, while it winds down."""
    failed: bool = field(default=False, init=False)
    """Whether the run was refused or ended with an error."""
    _options: RunOptions = field(default_factory=RunOptions, init=False)
    _completed: bool = field(default=False, init=False)
    _unfinished: _Unfinished | None = field(default=None, init=False)

    @property
    def thread_id(self) -> str:
        return self.adapter.run_input.thread_id

    async def frames(self) -> AsyncIterator[str]:
        """The run as encoded SSE frames; never raises for a failed run."""
        # The run this one replaces must save first, or both saves conflict.
        if self.replaces is not None:
            await asyncio.wait({self.replaces}, timeout=REPLACED_RUN_TIMEOUT_S)
        try:
            self._options = await self._prepare()
        except RunRejectedError as exc:
            logger.info("Run rejected: thread=%s code=%s", self.thread_id, exc.code)
            events = self._rejection(exc.code, str(exc))
        except Exception:
            logger.exception("Preparing the run failed: thread=%s", self.thread_id)
            events = self._rejection(RUN_FAILED, RUN_FAILED_MESSAGE)
        else:
            events = self._events()
        async for frame in self.adapter.encode_stream(events):
            yield frame

    async def settle(self) -> None:
        """Store what a stopped or failed run left behind.

        Call it after ``frames``, so that the client need not wait for it.
        """
        if self._unfinished is None:
            return
        await self._save(self._unfinished.messages)
        await self._finish(self._unfinished.status, self._unfinished.new_messages)

    async def _prepare(self) -> RunOptions:
        if self.agent.prepare_run is not None:
            return await self.agent.prepare_run(self.user, self.adapter.run_input)
        if self.agent.deps_factory is not None:
            return RunOptions(deps=self.agent.deps_factory(self.user))
        return RunOptions()

    async def _rejection(self, code: str, message: str) -> AsyncIterator[BaseEvent]:
        self.failed = True
        run_input = self.adapter.run_input
        yield RunStartedEvent(thread_id=run_input.thread_id, run_id=run_input.run_id)
        yield RunErrorEvent(code=code, message=message)

    async def _events(self) -> AsyncIterator[BaseEvent]:
        with capture_run_messages() as messages:
            events = self.adapter.run_stream(
                deps=self._options.deps,
                model=self._options.model,
                model_settings=self._options.model_settings,
                toolsets=self._options.toolsets,
                capabilities=self._options.capabilities,
                instructions=self._instructions(),
                usage_limits=await self._turn_limits(),
                cancellation_token=self.token,
                on_complete=self._on_complete,
                on_cancel=self._on_cancel,
            )
            if self.agent.a2ui:
                transformer = A2uiStreamTransformer(fmt=self.agent.a2ui_format)
                events = transformer.wrap(events)
            async for event in events:
                if isinstance(event, RunErrorEvent):
                    yield self._on_error(event, messages)
                else:
                    yield event
                if isinstance(event, RunStartedEvent):
                    for code in self._options.notices:
                        yield CustomEvent(name=NOTICE_EVENT, value=code)

    def _instructions(self) -> str | None:
        context = filter_context(self.adapter.run_input.context, a2ui=self.agent.a2ui)
        parts = [self._options.instructions, context_instructions(context)]
        return "\n\n".join(part for part in parts if part) or None

    async def _turn_limits(self) -> UsageLimits:
        """Limit the requests of this turn.

        A stored conversation carries the usage of all its turns, so a fixed
        limit would end every long thread for good.
        """
        used = 0
        if self.store is not None:
            record = await self.store.read_record(self.thread_id)
            used = record.usage.requests if record is not None else 0
        return UsageLimits(request_limit=used + self._options.max_requests)

    async def _on_complete(self, result: AgentRunResult[Any]) -> None:
        self._completed = True
        await self._finish("completed", result.new_messages())

    async def _on_cancel(self, cancelled: RunCancelled) -> None:
        self._unfinished = _Unfinished(
            "cancelled", cancelled.all_messages(), cancelled.new_messages()
        )

    def _on_error(
        self, event: RunErrorEvent, messages: list[ModelMessage]
    ) -> RunErrorEvent:
        self.failed = True
        logger.warning(
            "Run failed: thread=%s error=%s",
            self.thread_id,
            event.message[:_LOGGED_ERROR_CHARS],
        )
        if not self._completed and self._unfinished is None:
            self._unfinished = _Unfinished("failed", tuple(messages))
        if event.code in INTERNAL_ERROR_CODES and not self.agent.expose_errors:
            event.message = RUN_FAILED_MESSAGE
        return event

    async def _save(self, messages: Sequence[ModelMessage]) -> None:
        if self.store is None or not messages:
            return
        scope = history_scope(self.user.user_id)
        await save_unfinished(self.store, self.thread_id, scope, messages)

    async def _finish(
        self, status: RunStatus, new_messages: Sequence[ModelMessage]
    ) -> None:
        if self._options.on_finish is None:
            return
        outcome = RunOutcome(self.thread_id, status, tuple(new_messages))
        try:
            await self._options.on_finish(outcome)
        except Exception:
            logger.exception("Finish hook failed: thread=%s", self.thread_id)
