"""Tests for the event access markers read by the session filter."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from appkit_user.authentication.access import (
    admin_state,
    dotted_name,
    is_admin_state,
    is_public_handler,
    public_event,
    public_state,
)


def _handler() -> Callable[..., Any]:
    def handler(self: Any) -> None:
        return None

    return handler


class _Plain:
    pass


@admin_state
class _Admin:
    pass


class _AdminChild(_Admin):
    pass


@public_state
class _Public:
    pass


class _PublicChild(_Public):
    pass


class TestPublicHandlers:
    def test_unmarked_handler_is_protected(self) -> None:
        assert is_public_handler(_Plain, _handler()) is False

    def test_public_event_marks_one_handler(self) -> None:
        marked = public_event(_handler())

        assert is_public_handler(_Plain, marked) is True
        assert is_public_handler(_Plain, _handler()) is False

    def test_public_state_covers_every_handler(self) -> None:
        assert is_public_handler(_Public, _handler()) is True

    def test_public_state_does_not_cover_substates(self) -> None:
        assert is_public_handler(_PublicChild, _handler()) is False

    def test_configured_pattern_makes_a_state_public(self) -> None:
        pattern = f"{_Plain.__module__}.*"

        assert is_public_handler(_Plain, _handler(), [pattern]) is True
        assert is_public_handler(_Plain, _handler(), ["other.module.*"]) is False

    def test_mantine_ui_states_are_public_by_default(self) -> None:
        from appkit_mantine.states import LoadingState  # noqa: PLC0415

        assert is_public_handler(LoadingState, _handler()) is True


class TestAdminStates:
    def test_unmarked_state_is_not_admin_only(self) -> None:
        assert is_admin_state(_Plain) is False

    def test_marked_state_is_admin_only(self) -> None:
        assert is_admin_state(_Admin) is True

    def test_substates_of_an_admin_state_are_admin_only(self) -> None:
        assert is_admin_state(_AdminChild) is True

    def test_dotted_name_is_module_and_qualname(self) -> None:
        assert dotted_name(_Plain) == f"{__name__}._Plain"
