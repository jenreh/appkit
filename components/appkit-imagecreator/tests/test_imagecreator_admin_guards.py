"""The image generator admin state is guarded on the server."""

from __future__ import annotations

import inspect
from unittest.mock import AsyncMock, patch

import pytest

from appkit_imagecreator.admin_state import ImageGeneratorAdminState
from appkit_user.authentication.access import is_admin_state
from appkit_user.authentication.decorators import GUARD_ATTRIBUTE


def test_state_is_admin_only() -> None:
    assert is_admin_state(ImageGeneratorAdminState)


def test_every_async_handler_checks_for_an_admin() -> None:
    handlers = {
        name: handler.fn
        for name, handler in ImageGeneratorAdminState.event_handlers.items()
        if inspect.iscoroutinefunction(handler.fn)
        or inspect.isasyncgenfunction(handler.fn)
    }

    assert handlers
    assert [
        name
        for name, fn in handlers.items()
        if getattr(fn, GUARD_ATTRIBUTE, None) != "requires_admin"
    ] == []


@pytest.mark.asyncio
async def test_refused_caller_never_reaches_the_repository(
    caller_is_admin: AsyncMock,
) -> None:
    refusal = object()
    caller_is_admin.return_value = (True, refusal)
    delete = ImageGeneratorAdminState.__dict__["delete_generator"].fn
    with patch("appkit_imagecreator.admin_state.generator_model_repo") as repo:
        events = [e async for e in delete(object(), 1)]

    assert events == [refusal]
    repo.delete_by_id.assert_not_called()
