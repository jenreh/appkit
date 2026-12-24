"""A scripted stand-in for the model of the example agents."""

import json
from collections.abc import AsyncIterator

from pydantic_ai.messages import ModelMessage, ModelRequest, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel

from appkit_assistant.chat.models import ChatModel
from appkit_copilotkit_demo.shared.model import MODEL_ID

EXAMPLE_MODEL = ChatModel(
    model_id=MODEL_ID,
    label="Free Router",
    name="openrouter/free",
    provider="openrouter",
    supports_tools=True,
    api_key="test",  # pragma: allowlist secret
)


class ModelScript:
    """Plays the queued tool calls, then repeats the last tool result."""

    def __init__(self) -> None:
        self._calls: list[tuple[str, dict[str, object]]] = []
        self.instructions = ""
        """What the model was told in its latest request."""

    def call(self, tool: str, **args: object) -> None:
        self._calls.append((tool, args))

    def model(self) -> FunctionModel:
        return FunctionModel(stream_function=self._stream)

    async def _stream(
        self, messages: list[ModelMessage], info: AgentInfo
    ) -> AsyncIterator[str | dict[int, DeltaToolCall]]:
        self.instructions = info.instructions or ""
        if self._calls:
            tool, args = self._calls.pop(0)
            yield {0: DeltaToolCall(name=tool, json_args=json.dumps(args))}
            return
        last = messages[-1]
        parts = last.parts if isinstance(last, ModelRequest) else []
        returns = [part for part in parts if isinstance(part, ToolReturnPart)]
        yield returns[-1].model_response_str() if returns else "Hello."
