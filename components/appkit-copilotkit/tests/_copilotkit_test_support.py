"""Shared helpers for appkit-copilotkit tests (unique name avoids clashes)."""

import json
import time
from collections.abc import AsyncIterator

from pydantic_ai import Agent
from pydantic_ai.messages import ModelMessage, ModelRequest, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel

from appkit_copilotkit.backend.runtime import RunTracker

FRONTEND_TOOL = {
    "name": "set_color",
    "description": "Set a color.",
    "parameters": {"type": "object", "properties": {"color": {"type": "string"}}},
}


async def scripted(
    messages: list[ModelMessage], _info: AgentInfo
) -> AsyncIterator[str | dict[int, DeltaToolCall]]:
    request = messages[-1]
    if not isinstance(request, ModelRequest):
        raise TypeError(type(request))
    returns = [p for p in request.parts if isinstance(p, ToolReturnPart)]
    if returns:
        yield f"result={returns[-1].model_response_str()}"
        return
    prompt = str(request.parts[-1].content)
    if "color" in prompt:
        yield {
            0: DeltaToolCall(name="set_color", json_args=json.dumps({"color": "red"}))
        }
        return
    if "time" in prompt:
        yield {0: DeltaToolCall(name="server_time", json_args="{}")}
        return
    yield f"instructions={request.instructions or ''}"


def make_agent() -> Agent[None, str]:
    agent: Agent[None, str] = Agent(FunctionModel(stream_function=scripted))

    @agent.tool_plain
    def server_time() -> str:
        """Fixed server time."""
        return "12:00"

    return agent


def sse_events(body: str) -> list[dict]:
    return [
        json.loads(line.removeprefix("data: "))
        for line in body.splitlines()
        if line.startswith("data: ")
    ]


def run_body(messages: list[dict], **extra: object) -> dict:
    return {
        "threadId": "thread-1",
        "runId": "run-1",
        "state": {},
        "tools": [],
        "context": [],
        "forwardedProps": {},
        "messages": messages,
        **extra,
    }


def wait_until_saved(tracker: RunTracker, thread_id: str = "thread-1") -> None:
    """A stopped or failed run is stored after its response has ended."""
    deadline = time.monotonic() + 3
    while tracker.is_running(thread_id):
        if time.monotonic() > deadline:
            raise TimeoutError("The run did not end")
        time.sleep(0.005)
