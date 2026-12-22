"""CopilotKit example page: five tabs, one agent each.

The todo tab shows every integration path: sidebar chat with suggestions, a
backend tool card, a frontend tool bridged to Reflex state, a human-in-the-loop
approval, agent context from a Reflex var and two-way shared state (todos).
The route planner tab draws a shared trip on a map; the dashboard tab renders
a dashboard the agent sends as shared state.
"""

import logging
from typing import Any

import reflex as rx
from reflex.event import EventSpec

import appkit_mantine as mn
from appkit_copilotkit import (
    FrontendToolSpec,
    HitlSpec,
    ToolRenderSpec,
    reject_tool_call,
    resolve_tool_call,
    tool_call_expired,
)
from appkit_copilotkit import copilotkit as ck

from app.components.navbar import app_navbar
from app.components.templates import authenticated
from app.copilotkit_a2ui_demo import A2UI_AGENT_ID
from app.copilotkit_dashboard_demo import DASHBOARD_AGENT_ID
from app.copilotkit_demo import COLORS, CONFIRM_CLEAR_TOOL, DEMO_AGENT_ID
from app.copilotkit_genui_demo import GENUI_AGENT_ID
from app.copilotkit_route_demo import ROUTE_AGENT_ID
from app.pages.examples.copilotkit_a2ui_examples import a2ui_tab
from app.pages.examples.copilotkit_dashboard_examples import (
    CopilotKitDashboardState,
    dashboard_tab,
)
from app.pages.examples.copilotkit_genui_examples import genui_tab
from app.pages.examples.copilotkit_route_examples import (
    CopilotKitRouteState,
    route_tab,
)
from app.pages.examples.copilotkit_threads import (
    CopilotKitThreadState,
    has_thread,
    preload_threads,
    run_error_text,
    sidebar_frame,
    thread_id,
)

TAB_AGENT_IDS = (
    DEMO_AGENT_ID,
    ROUTE_AGENT_ID,
    DASHBOARD_AGENT_ID,
    GENUI_AGENT_ID,
    A2UI_AGENT_ID,
)

logger = logging.getLogger(__name__)

MAX_LOG_ENTRIES = 8

SET_ACCENT_COLOR = FrontendToolSpec(
    name="set_accent_color",
    description="Change the accent color of the demo card.",
    parameters={
        "type": "object",
        "properties": {"color": {"type": "string", "enum": list(COLORS)}},
        "required": ["color"],
    },
)

CONFIRM_CLEAR = HitlSpec(
    name=CONFIRM_CLEAR_TOOL,
    description="Ask the user before removing every todo.",
    parameters={
        "type": "object",
        "properties": {"message": {"type": "string"}},
        "required": ["message"],
    },
    title="Clear the todo list?",
    message_field="message",
)

TOOL_CARDS = [
    ToolRenderSpec(name="get_server_time", title="Server time"),
    ToolRenderSpec(name="add_todo", title="Add todo", arg_fields=["text"]),
    ToolRenderSpec(name="complete_todo", title="Complete todo"),
    ToolRenderSpec(name="remove_todo", title="Remove todo", arg_fields=["text"]),
    ToolRenderSpec(name="clear_todos", title="Clear todos"),
    ToolRenderSpec(name=SET_ACCENT_COLOR.name, title="Accent color"),
]

SUGGESTIONS = [
    {"title": "Change color", "message": "Make the page look like the sea"},
    {"title": "Server time", "message": "What time is it in Tokyo?"},
    {"title": "Plan a party", "message": "Add todos for a birthday party"},
    {"title": "Clear todos", "message": "Clear the list"},
]


class CopilotKitDemoState(rx.State):
    accent_color: str = "blue"
    context_note: str = "The user prefers short answers."
    todos: list[dict[str, Any]] = []
    new_todo: str = ""
    run_status: str = "idle"
    tool_log: list[str] = []
    last_error: str = ""

    @rx.var
    def agent_state(self) -> dict[str, Any]:
        return {"todos": self.todos}

    @rx.var
    def open_todos(self) -> int:
        return sum(1 for todo in self.todos if not todo.get("done"))

    def _log(self, entry: str) -> None:
        if entry not in self.tool_log:
            self.tool_log = [entry, *self.tool_log][:MAX_LOG_ENTRIES]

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


def _todo_row(todo: rx.Var, index: rx.Var) -> rx.Component:
    return mn.checkbox(
        label=todo["text"].to(str),
        checked=todo["done"].to(bool),
        on_change=lambda _: CopilotKitDemoState.toggle_todo(index),
    )


def _todo_card() -> rx.Component:
    return mn.paper(
        mn.stack(
            mn.group(
                mn.text("Shared state: todos", fw=600),
                mn.badge(CopilotKitDemoState.open_todos.to_string() + " open"),
                justify="space-between",
            ),
            rx.cond(
                CopilotKitDemoState.todos.length() > 0,
                mn.stack(rx.foreach(CopilotKitDemoState.todos, _todo_row), gap="xs"),
                mn.text("No todos yet. Ask the agent to plan something.", c="dimmed"),
            ),
            mn.group(
                mn.text_input(
                    placeholder="Add a todo locally",
                    value=CopilotKitDemoState.new_todo,
                    on_change=CopilotKitDemoState.set_new_todo,
                    flex="1",
                ),
                mn.button("Add", on_click=CopilotKitDemoState.add_local_todo),
            ),
        ),
        with_border=True,
        p="md",
    )


def _status_card() -> rx.Component:
    return mn.paper(
        mn.stack(
            mn.group(
                mn.text("Accent color (frontend tool):"),
                mn.badge(
                    CopilotKitDemoState.accent_color,
                    color=CopilotKitDemoState.accent_color,
                    size="lg",
                ),
            ),
            mn.group(
                mn.text("Run status:"),
                mn.badge(CopilotKitDemoState.run_status, variant="outline"),
            ),
            mn.text_input(
                label="Agent context (useAgentContext)",
                value=CopilotKitDemoState.context_note,
                on_change=CopilotKitDemoState.set_context_note,
            ),
            mn.text("Completed tool calls", fw=600, size="sm"),
            rx.foreach(
                CopilotKitDemoState.tool_log,
                lambda entry: mn.text(entry, size="xs", c="dimmed"),
            ),
            rx.cond(
                CopilotKitDemoState.last_error != "",
                mn.alert(
                    CopilotKitDemoState.last_error,
                    color="red",
                    title="CopilotKit error",
                ),
            ),
        ),
        with_border=True,
        p="md",
    )


def _copilot() -> rx.Component:
    return ck(
        ck.frontend_tools(
            [SET_ACCENT_COLOR],
            on_tool_call=CopilotKitDemoState.handle_tool_call,
        ),
        ck.agent_context(
            description="Note from the demo page",
            value=CopilotKitDemoState.context_note,
        ),
        ck.agent_state_sync(
            agent_id=DEMO_AGENT_ID,
            state=CopilotKitDemoState.agent_state,
            on_state_change=CopilotKitDemoState.handle_state_change,
        ),
        ck.run_events(
            agent_id=DEMO_AGENT_ID,
            on_run_started=CopilotKitDemoState.handle_run_started,
            on_run_finished=CopilotKitDemoState.handle_run_finished,
            on_run_error=CopilotKitDemoState.handle_run_error,
        ),
        ck.chat_suggestions(suggestions=SUGGESTIONS, agent_id=DEMO_AGENT_ID),
        ck.tool_renderers(
            TOOL_CARDS, on_tool_call_rendered=CopilotKitDemoState.handle_tool_rendered
        ),
        ck.human_in_the_loop(
            [CONFIRM_CLEAR],
            on_tool_call_rendered=CopilotKitDemoState.handle_tool_rendered,
        ),
        ck.default_tool_renderer(),
        rx.cond(
            has_thread(),
            ck.sidebar(
                agent_id=DEMO_AGENT_ID,
                thread_id=thread_id(DEMO_AGENT_ID),
                is_modal_default_open=True,
                labels={"modalHeaderTitle": "AppKit Copilot"},
            ),
        ),
        agent_id=DEMO_AGENT_ID,
        on_error=CopilotKitDemoState.handle_error,
    )


def todo_tab() -> rx.Component:
    """Status card, todo list and chat of the todo tab."""
    return mn.stack(
        mn.text(
            "Chat in the sidebar, in your own words: 'add todos for a birthday "
            "party', 'I bought the cake', 'make the page look like the sea' or "
            "'clear the list'. The agent also reads the note below.",
            c="dimmed",
        ),
        mn.simple_grid(
            _status_card(),
            _todo_card(),
            cols={"base": 1, "md": 2},
        ),
        sidebar_frame(_copilot()),
        gap="md",
    )


def _tab(label: str, value: str, icon: str) -> rx.Component:
    return mn.tabs.tab(label, value=value, left_section=rx.icon(icon, size=16))


@authenticated(
    route="/examples/copilotkit",
    title="CopilotKit",
    navbar=app_navbar(),
    with_header=False,
    on_load=[
        CopilotKitThreadState.ensure_session_key,
        CopilotKitDemoState.reset_run_status,
        CopilotKitRouteState.reset_run_status,
        CopilotKitDashboardState.reset_run_status,
    ],
)
def copilotkit_examples() -> rx.Component:
    # Panels unmount when hidden: only one copilot provider (and sidebar) is
    # mounted at a time, and the map gets its real size when shown.
    return mn.container(
        mn.stack(
            mn.group(
                mn.title("CopilotKit", order=2),
                mn.button(
                    "New conversation",
                    left_section=rx.icon("message-square-plus", size=16),
                    variant="light",
                    on_click=CopilotKitThreadState.new_conversation,
                ),
                justify="space-between",
            ),
            mn.text(
                "The server keeps each chat (cards included): switch tabs or "
                "reload the page and the conversation is still there.",
                c="dimmed",
                size="sm",
            ),
            preload_threads(TAB_AGENT_IDS),
            mn.tabs(
                mn.tabs.list(
                    _tab("Todos & tools", "todos", "list-checks"),
                    _tab("Route planner", "route", "map"),
                    _tab("Sales dashboard", "dashboard", "chart-column"),
                    _tab("Generative UI", "genui", "sparkles"),
                    _tab("A2UI", "a2ui", "layout-dashboard"),
                ),
                mn.tabs.panel(todo_tab(), value="todos", pt="md"),
                mn.tabs.panel(route_tab(), value="route", pt="md"),
                mn.tabs.panel(dashboard_tab(), value="dashboard", pt="md"),
                mn.tabs.panel(genui_tab(), value="genui", pt="md"),
                mn.tabs.panel(a2ui_tab(), value="a2ui", pt="md"),
                default_value="todos",
                keep_mounted=False,
            ),
            gap="md",
        ),
        class_name="copilotkit-demo",
        size="xl",
        w="100%",
        py="md",
    )
