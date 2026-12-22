"""Shared helpers for appkit-copilotkit-assistant tests."""

import json
import uuid
from collections.abc import AsyncIterator, Sequence

from pydantic_ai import Agent
from pydantic_ai.messages import ModelMessage, ModelRequest, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel

from appkit_copilotkit_assistant.configuration import FilesConfig
from appkit_copilotkit_assistant.files.blob_store import DatabaseBlobStore
from appkit_copilotkit_assistant.files.chunking import Passage
from appkit_copilotkit_assistant.files.index import FileIndex, SearchHit
from appkit_copilotkit_assistant.files.service import FileService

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


class SimpleIndex(FileIndex):
    """Stands in for Postgres: finds passages that contain the query."""

    def __init__(self) -> None:
        super().__init__()
        self.passages: list[tuple[uuid.UUID, Passage]] = []

    async def add(self, file_id: uuid.UUID, passages: Sequence[Passage]) -> None:
        self.passages += [(file_id, passage) for passage in passages]

    async def search(
        self,
        user_id: int,  # noqa: ARG002
        thread_id: str,  # noqa: ARG002
        query: str,
        *,
        limit: int,
    ) -> list[SearchHit]:
        return [
            SearchHit(file_id, "file", p.page, p.title, p.text)
            for file_id, p in self.passages
            if query in p.text
        ][:limit]


def make_files(**limits: int) -> FileService:
    config = FilesConfig.model_validate(limits)
    return FileService(config, DatabaseBlobStore(), SimpleIndex())
