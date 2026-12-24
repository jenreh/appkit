"""Tab of the todo demo: status card, todo list and chat.

It shows every integration path: sidebar chat with suggestions, a backend tool
card, a frontend tool bridged to Reflex state, a human-in-the-loop approval,
agent context from a Reflex var and two-way shared state (todos).
"""

import reflex as rx

import appkit_mantine as mn
from appkit_copilotkit import HitlSpec, ToolRenderSpec
from appkit_copilotkit import copilotkit as ck
from appkit_copilotkit_demo.shared.chat import chat_sidebar, sidebar_frame
from appkit_copilotkit_demo.shared.run_status import run_status_row, tool_call_log
from appkit_copilotkit_demo.todos.agent import CONFIRM_CLEAR_TOOL, TODO_AGENT_ID
from appkit_copilotkit_demo.todos.state import SET_ACCENT_COLOR, TodoPageState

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


def _todo_row(todo: rx.Var, index: rx.Var) -> rx.Component:
    return mn.checkbox(
        label=todo["text"].to(str),
        checked=todo["done"].to(bool),
        on_change=lambda _: TodoPageState.toggle_todo(index),
    )


def _todo_card() -> rx.Component:
    return mn.paper(
        mn.stack(
            mn.group(
                mn.text("Shared state: todos", fw=600),
                mn.badge(TodoPageState.open_todos.to_string() + " open"),
                justify="space-between",
            ),
            rx.cond(
                TodoPageState.todos.length() > 0,
                mn.stack(rx.foreach(TodoPageState.todos, _todo_row), gap="xs"),
                mn.text("No todos yet. Ask the agent to plan something.", c="dimmed"),
            ),
            mn.group(
                mn.text_input(
                    placeholder="Add a todo locally",
                    value=TodoPageState.new_todo,
                    on_change=TodoPageState.set_new_todo,
                    flex="1",
                ),
                mn.button("Add", on_click=TodoPageState.add_local_todo),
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
                    TodoPageState.accent_color,
                    color=TodoPageState.accent_color,
                    size="lg",
                ),
            ),
            run_status_row(TodoPageState),
            mn.text_input(
                label="Agent context (useAgentContext)",
                value=TodoPageState.context_note,
                on_change=TodoPageState.set_context_note,
            ),
            tool_call_log(TodoPageState),
        ),
        with_border=True,
        p="md",
    )


def _copilot() -> rx.Component:
    return ck(
        ck.frontend_tools(
            [SET_ACCENT_COLOR],
            on_tool_call=TodoPageState.handle_tool_call,
        ),
        ck.agent_context(
            description="Note from the demo page",
            value=TodoPageState.context_note,
        ),
        ck.agent_state_sync(
            agent_id=TODO_AGENT_ID,
            state=TodoPageState.agent_state,
            on_state_change=TodoPageState.handle_state_change,
        ),
        ck.run_events(
            agent_id=TODO_AGENT_ID,
            on_run_started=TodoPageState.handle_run_started,
            on_run_finished=TodoPageState.handle_run_finished,
            on_run_error=TodoPageState.handle_run_error,
        ),
        ck.chat_suggestions(suggestions=SUGGESTIONS, agent_id=TODO_AGENT_ID),
        ck.tool_renderers(
            TOOL_CARDS, on_tool_call_rendered=TodoPageState.handle_tool_rendered
        ),
        ck.human_in_the_loop(
            [CONFIRM_CLEAR],
            on_tool_call_rendered=TodoPageState.handle_tool_rendered,
        ),
        ck.default_tool_renderer(),
        chat_sidebar(TODO_AGENT_ID, "AppKit Copilot"),
        agent_id=TODO_AGENT_ID,
        on_error=TodoPageState.handle_error,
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
