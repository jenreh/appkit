"""Scripted A2UI agent shared by the A2UI tests."""

import json
from collections.abc import AsyncIterator

from pydantic_ai import Agent
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    RetryPromptPart,
    ToolReturnPart,
    UserPromptPart,
)
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel

from appkit_a2ui.constants import APPKIT_MANTINE_CATALOG_ID
from appkit_copilotkit.a2ui_tools import a2ui_toolset

GOOD_SPEC = (
    "root = Stack([title, kpis])\n"
    'title = Title("Sales", 2)\n'
    "kpis = SimpleGrid([k1, k2], 2)\n"
    'k1 = Stat("Revenue", "$4M", "+12%", "up")\n'
    'k2 = Stat("Orders", "1,204")\n'
    '$/note = "hello"\n'
)
BAD_SPEC = "root = Stack([a])\na = Nope(1)\n"
CHUNK = 7


def render_args(spec: str, surface_id: str = "dash") -> str:
    return json.dumps(
        {
            "surface_id": surface_id,
            "catalog_id": APPKIT_MANTINE_CATALOG_ID,
            "spec": spec,
        }
    )


async def _stream_tool(name: str, args: str) -> AsyncIterator[dict[int, DeltaToolCall]]:
    yield {
        0: DeltaToolCall(
            name=name, json_args="", tool_call_id=f"call-{name}-{len(args)}"
        )
    }
    for i in range(0, len(args), CHUNK):
        yield {0: DeltaToolCall(json_args=args[i : i + CHUNK])}


def _last_user_text(messages: list[ModelMessage]) -> str:
    for message in reversed(messages):
        if isinstance(message, ModelRequest):
            for part in reversed(message.parts):
                if isinstance(part, UserPromptPart):
                    return str(part.content)
    return ""


async def scripted_a2ui(
    messages: list[ModelMessage], _info: AgentInfo
) -> AsyncIterator[str | dict[int, DeltaToolCall]]:
    request = messages[-1]
    assert isinstance(request, ModelRequest)  # noqa: S101
    returns = [p for p in request.parts if isinstance(p, ToolReturnPart)]
    retries = [p for p in request.parts if isinstance(p, RetryPromptPart)]
    prompt = _last_user_text(messages)
    if "A2UI user action" in prompt:
        yield "action-seen:" + prompt
        return
    failed = [
        r
        for r in returns
        if "rendered" not in str(r.content) and "updated" not in str(r.content)
    ]
    if retries or failed:
        async for d in _stream_tool("render_a2ui", render_args(GOOD_SPEC)):
            yield d
        return
    if returns:
        yield "Done."
        return
    if "bad" in prompt:
        async for d in _stream_tool("render_a2ui", render_args(BAD_SPEC)):
            yield d
        return
    if "update" in prompt:
        args = json.dumps({"surface_id": "dash", "path": "/note", "value": "changed"})
        async for d in _stream_tool("update_a2ui_data", args):
            yield d
        return
    async for d in _stream_tool("render_a2ui", render_args(GOOD_SPEC)):
        yield d


def make_a2ui_agent() -> Agent[None, str]:
    return Agent(
        FunctionModel(stream_function=scripted_a2ui), toolsets=[a2ui_toolset()]
    )
