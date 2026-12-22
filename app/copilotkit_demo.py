"""Todo agent for the CopilotKit example page.

It covers every integration path: backend tools (``get_server_time``), tools
that change the shared todo list, the frontend tool ``set_accent_color`` and
the approval ``confirm_clear_todos``. The page brings the last two along.
"""

import logging
from datetime import UTC, datetime

from pydantic import BaseModel
from pydantic_ai import Agent, RunContext, ToolReturn
from pydantic_ai.ui import StateDeps

from appkit_copilotkit.backend.runtime import (
    AgentRegistration,
    AgentRegistry,
    state_deps_factory,
    with_state_snapshot,
)

from app.copilotkit_model import example_run

logger = logging.getLogger(__name__)

DEMO_AGENT_ID = "default"
COLORS = ("red", "green", "blue", "violet", "orange", "teal", "grape", "pink")
CONFIRM_CLEAR_TOOL = "confirm_clear_todos"
INSTRUCTIONS = f"""\
You are the assistant of a demo page with a todo list and an accent color.
Answer in the language of the
user's latest message, briefly, and use the tools to act.
- When the user wants several todos, or a plan or checklist, add each step with
  its own add_todo call.
- Before you call clear_todos, always call {CONFIRM_CLEAR_TOOL}. Clear the list
  only when its result is "approved"; otherwise say that you kept the todos.
- You may also answer general questions."""


class Todo(BaseModel):
    text: str
    done: bool = False


class TodoState(BaseModel):
    todos: list[Todo] = []


demo_agent: Agent[StateDeps[TodoState], str] = Agent(
    deps_type=StateDeps[TodoState],
    name=DEMO_AGENT_ID,
    instructions=INSTRUCTIONS,
)


@demo_agent.instructions
def current_todos(ctx: RunContext[StateDeps[TodoState]]) -> str:
    """The list as it is now, including what the user changed on the page."""
    todos = ctx.deps.state.todos
    if not todos:
        return "The todo list is empty."
    lines = [
        f"{number}. [{'x' if todo.done else ' '}] {todo.text}"
        for number, todo in enumerate(todos, start=1)
    ]
    return "The todo list now:\n" + "\n".join(lines)


@demo_agent.tool_plain
def get_server_time() -> str:
    """Return the current server time (UTC) in ISO format."""
    return datetime.now(UTC).isoformat(timespec="seconds")


@demo_agent.tool(sequential=True)
def add_todo(ctx: RunContext[StateDeps[TodoState]], text: str) -> ToolReturn:
    """Add a todo item to the shared list."""
    ctx.deps.state.todos.append(Todo(text=text))
    return with_state_snapshot(f"Added '{text}'", ctx.deps.state)


@demo_agent.tool(sequential=True)
def complete_todo(
    ctx: RunContext[StateDeps[TodoState]], number: int, done: bool = True
) -> ToolReturn:
    """Mark the todo with the given 1-based number as done (or open again)."""
    todos = ctx.deps.state.todos
    if not 1 <= number <= len(todos):
        return with_state_snapshot(f"There is no todo {number}", ctx.deps.state)
    todo = todos[number - 1]
    todo.done = done
    verb = "Completed" if done else "Reopened"
    return with_state_snapshot(f"{verb} '{todo.text}'", ctx.deps.state)


@demo_agent.tool(sequential=True)
def remove_todo(ctx: RunContext[StateDeps[TodoState]], text: str) -> ToolReturn:
    """Remove one todo, given its exact text."""
    todos = ctx.deps.state.todos
    found = next((todo for todo in todos if todo.text == text), None)
    if found is None:
        return with_state_snapshot(f"There is no todo '{text}'", ctx.deps.state)
    todos.remove(found)
    return with_state_snapshot(f"Removed '{text}'", ctx.deps.state)


@demo_agent.tool(sequential=True)
def clear_todos(ctx: RunContext[StateDeps[TodoState]]) -> ToolReturn:
    """Remove every todo. Only call after the user approved it."""
    count = len(ctx.deps.state.todos)
    ctx.deps.state.todos = []
    return with_state_snapshot(f"Removed {count} todos", ctx.deps.state)


def register_demo_agent(registry: AgentRegistry) -> None:
    registry.register(
        AgentRegistration(
            agent_id=DEMO_AGENT_ID,
            agent=demo_agent,
            description="Manages a todo list on the page",
            display_name="Demo",
            prepare_run=example_run(state_deps_factory(TodoState)),
        )
    )
