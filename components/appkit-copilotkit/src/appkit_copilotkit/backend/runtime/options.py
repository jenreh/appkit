"""What an agent can decide per run, and what a run leaves behind."""

from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from ag_ui.core import ActivitySnapshotEvent, RunAgentInput
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.messages import ModelMessage, ModelResponse
from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings
from pydantic_ai.toolsets import AbstractToolset
from pydantic_ai.usage import RequestUsage

from appkit_a2ui.actions import A2uiAction
from appkit_auth.users import User

RunStatus = Literal["completed", "cancelled", "failed"]


class RunRejectedError(Exception):
    """A run (or MCP App request) is refused; ``code`` reaches the browser."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class RunOutcome:
    """What a finished run added to its thread."""

    thread_id: str
    status: RunStatus
    new_messages: tuple[ModelMessage, ...] = ()

    @property
    def usage(self) -> RequestUsage:
        """Tokens of this run only, not of the whole thread."""
        total = RequestUsage()
        for message in self.new_messages:
            if isinstance(message, ModelResponse):
                total += message.usage
        return total


@dataclass(frozen=True, kw_only=True)
class RunOptions:
    """Everything that may differ from run to run of one shared agent."""

    deps: Any = None
    model: Model | str | None = None
    model_settings: ModelSettings | None = None
    toolsets: Sequence[AbstractToolset[Any]] = ()
    capabilities: Sequence[AbstractCapability[Any]] = ()
    instructions: str | None = None
    notices: Sequence[str] = ()
    """Codes the page shows as hints, for example that a file was cut."""
    max_requests: int = 50
    """Model requests one turn may make (tool loops)."""
    on_finish: Callable[[RunOutcome], Awaitable[None]] | None = None
    """Called once the thread is saved. The client sees the end of a completed
    run after that, and the end of a stopped or failed run before."""


@dataclass(frozen=True)
class McpAppRequest:
    """A ``resources/read`` or ``tools/call`` of an MCP App page.

    Everything in it comes from the browser: check access to the server.
    """

    thread_id: str
    server_id: str
    method: str
    params: dict[str, Any]


PrepareRun = Callable[[User, RunAgentInput], Awaitable[RunOptions]]
McpAppHandler = Callable[[User, McpAppRequest], Awaitable[dict[str, Any]]]
SurfaceActionHandler = Callable[
    [User, str, A2uiAction], Awaitable[Awaitable[ActivitySnapshotEvent] | None]
]
