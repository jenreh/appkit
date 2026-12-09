"""Demo agent for the CopilotKit example page.

Uses a scripted pydantic-ai ``FunctionModel`` so the page works without API
keys. The script covers every integration path:

- "color"/"farbe" + a color name: frontend tool ``set_accent_color``
- "time"/"zeit": backend tool ``get_server_time``
- "add <text>"/"todo <text>": backend tool ``add_todo`` (shared state)
- "done <n>"/"erledigt <n>": backend tool ``complete_todo`` (shared state)
- "clear"/"leeren": human-in-the-loop ``confirm_clear_todos``, then
  ``clear_todos`` when approved
- "slow"/"langsam": streams slowly (for testing stop)
- anything else: echoes the prompt and the agent context it received
"""

import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator
from datetime import UTC, datetime

from pydantic import BaseModel
from pydantic_ai import Agent, RunContext, ToolReturn
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel
from pydantic_ai.ui import StateDeps

from appkit_copilotkit.backend.runtime import (
    AgentRegistration,
    AgentRegistry,
    state_deps_factory,
    with_state_snapshot,
)

logger = logging.getLogger(__name__)

DEMO_AGENT_ID = "default"
COLORS = ("red", "green", "blue", "violet", "orange", "teal", "grape", "pink")
CONFIRM_CLEAR_TOOL = "confirm_clear_todos"
APPROVED = "approved"


class Todo(BaseModel):
    text: str
    done: bool = False


class TodoState(BaseModel):
    todos: list[Todo] = []


def last_request(messages: list[ModelMessage]) -> ModelRequest | None:
    last = messages[-1] if messages else None
    return last if isinstance(last, ModelRequest) else None


def user_text(request: ModelRequest) -> str:
    for part in request.parts:
        if isinstance(part, UserPromptPart) and isinstance(part.content, str):
            return part.content
    return ""


async def stream_words(text: str, delay: float) -> AsyncIterator[str]:
    for word in text.split(" "):
        await asyncio.sleep(delay)
        yield word + " "


def tool_call(name: str, **args: object) -> dict[int, DeltaToolCall]:
    return {0: DeltaToolCall(name=name, json_args=json.dumps(args))}


def after_tool(part: ToolReturnPart) -> dict[int, DeltaToolCall] | str:
    """Scripted reaction to a tool result: a follow-up call or a reply."""
    content = part.model_response_str()
    if part.tool_name == CONFIRM_CLEAR_TOOL:
        if APPROVED in content:
            return tool_call("clear_todos")
        return "Okay, I kept your todos."
    return f"Tool {part.tool_name} returned: {content}"


def tool_for_prompt(text: str) -> dict[int, DeltaToolCall] | None:
    """Scripted tool call for a lower-cased prompt, if any."""
    if "color" in text or "farbe" in text:
        color = next((c for c in COLORS if c in text), "teal")
        return tool_call("set_accent_color", color=color)
    if "time" in text or "zeit" in text:
        return tool_call("get_server_time")
    if match := re.match(r"(?:add|todo)\s+(.+)", text):
        return tool_call("add_todo", text=match.group(1).strip())
    if match := re.match(r"(?:done|erledigt)\s+(\d+)", text):
        return tool_call("complete_todo", number=int(match.group(1)))
    if "clear" in text or "leeren" in text:
        return tool_call(CONFIRM_CLEAR_TOOL, message="Remove all todos?")
    return None


async def scripted_stream(
    messages: list[ModelMessage], _info: AgentInfo
) -> AsyncIterator[str | dict[int, DeltaToolCall]]:
    request = last_request(messages)
    if request is None:
        yield "Nothing to answer."
        return

    returns = [p for p in request.parts if isinstance(p, ToolReturnPart)]
    if returns:
        follow_up = after_tool(returns[-1])
        if isinstance(follow_up, dict):
            yield follow_up
            return
        async for chunk in stream_words(follow_up, 0.02):
            yield chunk
        return

    text = user_text(request).strip().lower()
    scripted_call = tool_for_prompt(text)
    if scripted_call is not None:
        yield scripted_call
        return

    slow = "slow" in text or "langsam" in text
    instructions = request.instructions or ""
    reply = f"You said: {text}. Context I received: {instructions or 'none'}."
    if slow:
        reply = " ".join(f"word{i}" for i in range(60))
    async for chunk in stream_words(reply, 0.25 if slow else 0.02):
        yield chunk


demo_agent: Agent[StateDeps[TodoState], str] = Agent(
    FunctionModel(stream_function=scripted_stream),
    deps_type=StateDeps[TodoState],
)


@demo_agent.tool_plain
def get_server_time() -> str:
    """Return the current server time in ISO format."""
    return datetime.now(UTC).isoformat(timespec="seconds")


@demo_agent.tool
def add_todo(ctx: RunContext[StateDeps[TodoState]], text: str) -> ToolReturn:
    """Add a todo item to the shared list."""
    ctx.deps.state.todos.append(Todo(text=text))
    return with_state_snapshot(f"Added '{text}'", ctx.deps.state)


@demo_agent.tool
def complete_todo(ctx: RunContext[StateDeps[TodoState]], number: int) -> ToolReturn:
    """Mark the todo with the given 1-based number as done."""
    todos = ctx.deps.state.todos
    if not 1 <= number <= len(todos):
        return with_state_snapshot(f"There is no todo {number}", ctx.deps.state)
    todos[number - 1].done = True
    return with_state_snapshot(f"Completed '{todos[number - 1].text}'", ctx.deps.state)


@demo_agent.tool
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
            description="Scripted demo agent (no LLM)",
            display_name="Demo",
            deps_factory=state_deps_factory(TodoState),
        )
    )
