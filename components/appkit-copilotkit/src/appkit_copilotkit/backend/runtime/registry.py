"""Registry of pydantic-ai agents served by the CopilotKit runtime."""

import logging
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any, Literal

from pydantic_ai.agent import AbstractAgent

from appkit_user.authentication.backend.models import User

logger = logging.getLogger(__name__)

DepsFactory = Callable[[User], Any]


@dataclass(frozen=True)
class AgentRegistration:
    """One agent exposed under ``/agent/{agent_id}``."""

    agent_id: str
    agent: AbstractAgent[Any, Any]
    description: str = ""
    display_name: str | None = None
    deps_factory: DepsFactory | None = None
    """Builds fresh per-request deps (e.g. ``StateDeps``) for the session user."""
    a2ui: bool = False
    """The agent has the ``a2ui_toolset``: the runtime streams and guards A2UI."""
    a2ui_catalogs: tuple[str, ...] = ()
    """Catalog ids the agent may use (empty: all bundled catalogs)."""
    a2ui_format: Literal["express", "json"] = "express"

    @property
    def name(self) -> str:
        return self.display_name or self.agent_id


class AgentRegistry:
    """Maps agent ids to their registrations."""

    def __init__(self) -> None:
        self._agents: dict[str, AgentRegistration] = {}

    def register(self, registration: AgentRegistration) -> None:
        if registration.agent_id in self._agents:
            logger.warning("Replacing agent registration: %s", registration.agent_id)
        self._agents[registration.agent_id] = registration
        logger.debug("Registered CopilotKit agent: %s", registration.agent_id)

    def get(self, agent_id: str) -> AgentRegistration | None:
        return self._agents.get(agent_id)

    def __iter__(self) -> Iterator[AgentRegistration]:
        return iter(self._agents.values())

    def __len__(self) -> int:
        return len(self._agents)
