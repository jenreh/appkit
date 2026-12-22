"""What the assistant's runtime adds to a bare CopilotKit agent."""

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
from appkit_copilotkit.backend.runtime import AgentRegistration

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
    """Called once the thread is saved and before the client sees the end."""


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


@dataclass(frozen=True)
class ChatAgent(AgentRegistration):
    """An agent whose model, tools and limits are resolved for every run."""

    prepare_run: PrepareRun | None = None
    """Resolves the options of one run; replaces ``deps_factory``. Raise
    ``RunRejectedError`` to refuse the run. The input is untrusted."""
    mcp_app_handler: McpAppHandler | None = None
    """Answers requests of MCP App pages shown in the chat."""
    surface_action_handler: SurfaceActionHandler | None = None
    """Answers clicks on A2UI surfaces that are not the model's own, given the
    thread id. Resolves to the pending new state of the surface, or to
    ``None`` to leave the click to the model."""
    expose_errors: bool = False
    """Send error texts to the browser; ``False`` sends only a code."""
