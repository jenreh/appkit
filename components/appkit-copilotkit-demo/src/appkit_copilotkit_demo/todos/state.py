"""Page state of the todo demo."""

import logging
from typing import Any

import reflex as rx
from reflex.event import EventSpec

from appkit_copilotkit import (
    FrontendToolSpec,
    reject_tool_call,
    resolve_tool_call,
    tool_call_expired,
)
from appkit_copilotkit_demo.shared.run_status import RunStatusMixin
from appkit_copilotkit_demo.todos.agent import COLORS

logger = logging.getLogger(__name__)

SET_ACCENT_COLOR = FrontendToolSpec(
    name="set_accent_color",
    description="Change the accent color of the demo card.",
    parameters={
        "type": "object",
        "properties": {"color": {"type": "string", "enum": list(COLORS)}},
        "required": ["color"],
    },
)


class TodoPageState(RunStatusMixin, rx.State):
    accent_color: str = "blue"
    context_note: str = "The user prefers short answers."
    todos: list[dict[str, Any]] = []
    new_todo: str = ""

    @rx.var
    def agent_state(self) -> dict[str, Any]:
        return {"todos": self.todos}

    @rx.var
    def open_todos(self) -> int:
        return sum(1 for todo in self.todos if not todo.get("done"))

    @rx.event
    def set_context_note(self, value: str) -> None:
        self.context_note = value

    @rx.event
    def set_new_todo(self, value: str) -> None:
        self.new_todo = value

    @rx.event
    def add_local_todo(self) -> None:
        text = self.new_todo.strip()
        if text:
            self.todos = [*self.todos, {"text": text, "done": False}]
        self.new_todo = ""

    @rx.event
    def toggle_todo(self, index: int) -> None:
        if 0 <= index < len(self.todos):
            todos = [dict(todo) for todo in self.todos]
            todos[index]["done"] = not todos[index].get("done", False)
            self.todos = todos

    @rx.event
    def handle_state_change(self, state: dict[str, Any]) -> None:
        todos = state.get("todos", [])
        self.todos = [dict(todo) for todo in todos if isinstance(todo, dict)]

    @rx.event
    def handle_tool_call(
        self,
        tool_call_id: str,
        name: str,
        args: dict[str, Any],
        deadline_ms: float | None = None,
    ) -> EventSpec | None:
        if tool_call_expired(deadline_ms):
            logger.debug("Skipping expired frontend tool call: %s", name)
            return None
        logger.debug("Frontend tool call: %s", name)
        if name != SET_ACCENT_COLOR.name:
            return reject_tool_call(tool_call_id, f"Unknown tool {name}")
        color = str(args.get("color", ""))
        if color not in COLORS:
            return reject_tool_call(tool_call_id, f"Unsupported color {color}")
        self.accent_color = color
        return resolve_tool_call(tool_call_id, {"ok": True, "color": color})
