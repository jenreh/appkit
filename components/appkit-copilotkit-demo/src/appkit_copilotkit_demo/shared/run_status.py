"""Run status, tool log and errors of a chat, for the status card of a page."""

from collections.abc import Mapping
from types import MappingProxyType
from typing import Any, Final

import reflex as rx

import appkit_mantine as mn

MAX_LOG_ENTRIES = 8
_ERROR_TEXTS: Final[Mapping[str, str]] = MappingProxyType(
    {
        "model_rate_limited": (
            "The limit of requests to the model is reached. Try again in a minute."
        ),
        "model_overloaded": "The model is overloaded. Try again in a moment.",
    }
)


def run_error_text(info: Mapping[str, Any]) -> str:
    """What the page says about a failed run (payload of ``on_run_error``)."""
    return _ERROR_TEXTS.get(str(info.get("code")), str(info.get("message", "")))


class RunStatusMixin(rx.State, mixin=True):
    """Vars and handlers for ``ck.run_events`` and the tool renderers."""

    run_status: str = "idle"
    tool_log: list[str] = []
    last_error: str = ""

    def _log(self, entry: str) -> None:
        if entry not in self.tool_log:
            self.tool_log = [entry, *self.tool_log][:MAX_LOG_ENTRIES]

    @rx.event
    def handle_tool_rendered(self, call: dict[str, Any]) -> None:
        if call.get("status") == "complete":
            self._log(f"{call.get('name')}: {call.get('result')}")

    @rx.event
    def reset_run_status(self) -> None:
        """Drop a run status or error the state store kept from an earlier visit."""
        self.run_status = "idle"
        self.last_error = ""

    @rx.event
    def handle_run_started(self, _info: dict[str, Any]) -> None:
        self.run_status = "running"
        self.last_error = ""

    @rx.event
    def handle_run_finished(self, info: dict[str, Any]) -> None:
        self.run_status = str(info.get("outcome", "success"))

    @rx.event
    def handle_run_error(self, info: dict[str, Any]) -> None:
        self.run_status = "error"
        self.last_error = run_error_text(info)

    @rx.event
    def handle_error(self, error: dict[str, Any]) -> None:
        self.last_error = f"{error.get('code')}: {error.get('message')}"


def run_status_row(state: type[RunStatusMixin]) -> rx.Component:
    return mn.group(
        mn.text("Run status:"),
        mn.badge(state.run_status, variant="outline"),
    )


def tool_call_log(state: type[RunStatusMixin], **text_props: Any) -> rx.Component:
    """The completed tool calls and, if there is one, the last error."""
    return rx.fragment(
        mn.text("Completed tool calls", fw=600, size="sm"),
        rx.foreach(
            state.tool_log,
            lambda entry: mn.text(entry, size="xs", c="dimmed", **text_props),
        ),
        rx.cond(
            state.last_error != "",
            mn.alert(state.last_error, color="red", title="CopilotKit error"),
        ),
    )
