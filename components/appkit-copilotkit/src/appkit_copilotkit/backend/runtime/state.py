"""Helpers for agents with shared state (``StateDeps``).

The AG-UI adapter fills ``StateDeps.state`` from ``RunAgentInput.state``.
A tool that changes the state returns ``with_state_snapshot(...)`` so the
browser (and ``agent_state_sync``) receives the new state.
"""

from collections.abc import Callable
from typing import Any

from ag_ui.core import EventType, StateSnapshotEvent
from pydantic import BaseModel
from pydantic_ai import ToolReturn
from pydantic_ai.ui import StateDeps

from appkit_user.authentication.backend.models import User


def state_snapshot(state: BaseModel) -> StateSnapshotEvent:
    return StateSnapshotEvent(
        type=EventType.STATE_SNAPSHOT, snapshot=state.model_dump(mode="json")
    )


def with_state_snapshot(return_value: Any, state: BaseModel) -> ToolReturn:
    """Tool result that also emits a ``STATE_SNAPSHOT`` of ``state``."""
    return ToolReturn(return_value=return_value, metadata=[state_snapshot(state)])


def state_deps_factory[S: BaseModel](
    state_type: type[S],
) -> Callable[[User], StateDeps[S]]:
    """``deps_factory`` that gives every run fresh ``StateDeps`` of ``state_type``."""

    def factory(_user: User) -> StateDeps[S]:
        return StateDeps(state_type())

    return factory
