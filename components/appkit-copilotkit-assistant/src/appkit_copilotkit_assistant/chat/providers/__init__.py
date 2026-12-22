"""One module per provider; the only place that knows provider differences."""

from collections.abc import Mapping
from functools import lru_cache
from types import MappingProxyType
from typing import Final

from pydantic_ai.models import Model

from appkit_copilotkit_assistant.chat.models import PLACEHOLDER_TYPE, ChatModel
from appkit_copilotkit_assistant.chat.providers.base import (
    Provider,
    ProviderPlan,
    RunFeatures,
    SkillRef,
)
from appkit_copilotkit_assistant.chat.providers.claude import ClaudeModels
from appkit_copilotkit_assistant.chat.providers.compatible import COMPATIBLE
from appkit_copilotkit_assistant.chat.providers.gemini import GeminiModels
from appkit_copilotkit_assistant.chat.providers.lorem_ipsum import LoremIpsumModels
from appkit_copilotkit_assistant.chat.providers.openai import OpenAIModels
from appkit_copilotkit_assistant.chat.providers.perplexity import PerplexityModels
from appkit_copilotkit_assistant.chat.providers.whole_answer import WholeAnswerModel
from appkit_copilotkit.backend.runtime import RunRejectedError

PROVIDERS: Final[Mapping[str, Provider]] = MappingProxyType(
    {
        "openai": OpenAIModels(),
        "claude": ClaudeModels(),
        "gemini": GeminiModels(),
        "perplexity": PerplexityModels(),
        **COMPATIBLE,
        PLACEHOLDER_TYPE: LoremIpsumModels(),
    }
)


def _provider(model: ChatModel) -> Provider:
    try:
        return PROVIDERS[model.provider]
    except KeyError:
        raise RunRejectedError(
            "model_unavailable", f"Unknown provider: {model.provider}"
        ) from None


@lru_cache(maxsize=64)
def language_model(model: ChatModel) -> Model:
    """The client for ``model``, shared by all users.

    The whole configuration is the cache key, so an admin's change to a key or
    address creates a new client.
    """
    built = _provider(model).build(model)
    if model.stream or model.provider == PLACEHOLDER_TYPE:
        return built
    return WholeAnswerModel(built)


def plan_provider(model: ChatModel, features: RunFeatures) -> ProviderPlan:
    return _provider(model).plan(model, features)


__all__ = [
    "PROVIDERS",
    "Provider",
    "ProviderPlan",
    "RunFeatures",
    "SkillRef",
    "language_model",
    "plan_provider",
]
