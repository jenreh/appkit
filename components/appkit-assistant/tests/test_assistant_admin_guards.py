"""Every admin state of appkit-assistant is guarded on the server."""

from __future__ import annotations

import inspect
from typing import Any
from unittest.mock import AsyncMock, patch

import pytest

from appkit_assistant.state.ai_model_admin_state import AIModelAdminState
from appkit_assistant.state.file_manager_state import FileManagerState
from appkit_assistant.state.mcp_server_state import MCPServerState
from appkit_assistant.state.skill_admin_state import SkillAdminState
from appkit_assistant.state.system_prompt_state import SystemPromptState
from appkit_user.authentication.access import is_admin_state
from appkit_user.authentication.decorators import GUARD_ATTRIBUTE

ADMIN_STATES = [
    AIModelAdminState,
    FileManagerState,
    MCPServerState,
    SkillAdminState,
    SystemPromptState,
]


def _async_handlers(state_cls: type) -> dict[str, Any]:
    return {
        name: handler.fn
        for name, handler in state_cls.event_handlers.items()
        if inspect.iscoroutinefunction(handler.fn)
        or inspect.isasyncgenfunction(handler.fn)
    }


@pytest.mark.parametrize("state_cls", ADMIN_STATES, ids=lambda c: c.__name__)
def test_state_is_admin_only(state_cls: type) -> None:
    # The session filter refuses every event of it, sync setters included.
    assert is_admin_state(state_cls)


@pytest.mark.parametrize("state_cls", ADMIN_STATES, ids=lambda c: c.__name__)
def test_every_async_handler_checks_for_an_admin(state_cls: type) -> None:
    unguarded = [
        name
        for name, fn in _async_handlers(state_cls).items()
        if getattr(fn, GUARD_ATTRIBUTE, None) != "requires_admin"
    ]

    assert _async_handlers(state_cls)
    assert unguarded == []


@pytest.mark.asyncio
async def test_refused_caller_never_reaches_the_repository(
    caller_is_admin: AsyncMock,
) -> None:
    refusal = object()
    caller_is_admin.return_value = (True, refusal)
    delete_model = AIModelAdminState.__dict__["delete_model"].fn
    with patch("appkit_assistant.state.ai_model_admin_state.ai_model_repo") as repo:
        events = [e async for e in delete_model(object(), 1)]

    assert events == [refusal]
    repo.delete_by_id.assert_not_called()
