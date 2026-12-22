"""The AG-UI adapter with error codes in place of bare error texts."""

from collections.abc import AsyncIterator, Mapping
from types import MappingProxyType
from typing import Any, Final

from ag_ui.core import BaseEvent, RunAgentInput, RunErrorEvent
from pydantic_ai.exceptions import ModelHTTPError
from pydantic_ai.ui import UIEventStream
from pydantic_ai.ui.ag_ui import AGUIAdapter, AGUIEventStream

from appkit_copilotkit_assistant.runtime.options import RunRejectedError

RUN_FAILED: Final = "run_failed"
RUN_FAILED_MESSAGE: Final = "The run failed."

_CODE_BY_STATUS: Final[Mapping[int, str]] = MappingProxyType(
    {429: "model_rate_limited", 503: "model_overloaded", 529: "model_overloaded"}
)
# Their texts come from libraries and providers, not from us.
INTERNAL_ERROR_CODES: Final = frozenset({RUN_FAILED, *_CODE_BY_STATUS.values()})


def error_code(error: Exception) -> str:
    """What the browser may know about a failure."""
    if isinstance(error, RunRejectedError):
        return error.code
    if isinstance(error, ModelHTTPError):
        return _CODE_BY_STATUS.get(error.status_code, RUN_FAILED)
    return RUN_FAILED


class _ChatEventStream(AGUIEventStream[Any, Any]):
    async def on_error(self, error: Exception) -> AsyncIterator[BaseEvent]:
        async for event in super().on_error(error):
            if isinstance(event, RunErrorEvent):
                event.code = error_code(error)
            yield event


class ChatAdapter(AGUIAdapter[Any, Any]):
    """Reports failed runs with a code."""

    def build_event_stream(self) -> UIEventStream[RunAgentInput, BaseEvent, Any, Any]:
        return _ChatEventStream(
            self.run_input,
            accept=self.accept,
            ag_ui_version=self.ag_ui_version,
            include_usage=self.include_usage,
            manage_system_prompt=self.manage_system_prompt,
            preserve_file_data=self.preserve_file_data,
        )
