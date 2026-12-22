"""A placeholder model for demos and tests: random text, no network."""

import asyncio
import random
from collections.abc import AsyncIterator
from typing import Final

from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, DeltaThinkingPart, FunctionModel
from pydantic_ai.settings import ModelSettings

from appkit_copilotkit_assistant.chat.models import ChatModel
from appkit_copilotkit_assistant.chat.providers.base import ProviderPlan, RunFeatures

WORD_DELAY_S: Final = 0.01
_PARAGRAPHS: Final = (
    "Lorem ipsum dolor sit amet, consectetur adipiscing elit. Sed do eiusmod "
    "tempor incididunt ut labore et dolore magna aliqua.",
    "Ut enim ad minim veniam, quis nostrud exercitation ullamco laboris nisi ut "
    "aliquip ex ea commodo consequat.",
    "Duis aute irure dolor in reprehenderit in voluptate velit esse cillum dolore "
    "eu fugiat nulla pariatur.",
    "Excepteur sint occaecat cupidatat non proident, sunt in culpa qui officia "
    "deserunt mollit anim id est laborum.",
    "Integer posuere erat a ante venenatis dapibus posuere velit aliquet.",
    "Cras mattis consectetur purus sit amet fermentum. Nullam quis risus eget urna "
    "mollis ornare vel eu leo.",
    "Donec sed odio dui. Maecenas faucibus mollis interdum. Cras justo odio, "
    "dapibus ac facilisis in, egestas eget quam.",
)


async def _ramble(
    messages: list[ModelMessage],  # noqa: ARG001
    info: AgentInfo,  # noqa: ARG001
) -> AsyncIterator[str | dict[int, DeltaThinkingPart]]:
    yield {0: DeltaThinkingPart(content="I need to generate Lorem Ipsum content.")}
    for _ in range(random.randint(4, 8)):  # noqa: S311
        for word in random.choice(_PARAGRAPHS).split():  # noqa: S311
            await asyncio.sleep(WORD_DELAY_S)
            yield f"{word} "
        yield "\n\n"


class LoremIpsumModels:
    def build(self, model: ChatModel) -> FunctionModel:
        return FunctionModel(stream_function=_ramble, model_name=model.name)

    def plan(
        self,
        model: ChatModel,  # noqa: ARG002
        features: RunFeatures,  # noqa: ARG002
    ) -> ProviderPlan:
        return ProviderPlan(ModelSettings())
