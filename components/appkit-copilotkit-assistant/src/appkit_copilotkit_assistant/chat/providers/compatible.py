"""Providers with an OpenAI-compatible chat endpoint; all have a free tier."""

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final

from openai import AsyncOpenAI, Timeout
from pydantic_ai.models.ollama import OllamaModel
from pydantic_ai.models.openai import OpenAIChatModel, OpenAIChatModelSettings
from pydantic_ai.models.openrouter import OpenRouterModel
from pydantic_ai.models.zai import ZaiModel
from pydantic_ai.profiles.openai import OpenAIModelProfile
from pydantic_ai.providers.ollama import OllamaProvider
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.providers.openrouter import OpenRouterProvider
from pydantic_ai.providers.sambanova import SambaNovaProvider
from pydantic_ai.providers.zai import ZaiProvider

from appkit_copilotkit_assistant.chat.models import ChatModel
from appkit_copilotkit_assistant.chat.providers.base import ProviderPlan, RunFeatures

_TIMEOUT: Final = Timeout(300.0, connect=10.0)
# Free tiers count failed requests too, so a retry costs part of the quota.
_MAX_RETRIES: Final = 1
# pydantic-ai takes every model it does not know for one that sees images.
_SEES_IMAGES: Final = re.compile(
    r"gemma-4|qwen3\.8|llama-4|vision|-vl\b|glm-[\d.]+v", re.IGNORECASE
)


def _by_name(name: str) -> OpenAIModelProfile:
    return OpenAIModelProfile(
        supports_image_input=bool(_SEES_IMAGES.search(name)),
        supports_document_input=False,
    )


def _text_history(name: str) -> OpenAIModelProfile:
    """For endpoints that do not document reasoning in earlier messages."""
    return _by_name(name) | OpenAIModelProfile(
        openai_chat_send_back_thinking_parts=False,
        openai_supports_strict_tool_definition=False,
    )


def _images_as_listed(_name: str) -> OpenAIModelProfile:
    """OpenRouter's provider knows which of its models see images."""
    return OpenAIModelProfile(supports_document_input=False)


@dataclass(frozen=True)
class CompatibleModels:
    base_url: str | None
    """``None`` if the address differs for each account."""
    model_type: type[OpenAIChatModel] = OpenAIChatModel
    provider_type: Callable[..., Any] = OpenAIProvider
    profile: Callable[[str], OpenAIModelProfile] = _text_history

    def build(self, model: ChatModel) -> OpenAIChatModel:
        client = AsyncOpenAI(
            # The client insists on a key, also for a server that needs none.
            api_key=model.api_key or "none",
            base_url=model.base_url or self.base_url,
            timeout=_TIMEOUT,
            max_retries=_MAX_RETRIES,
        )
        return self.model_type(
            model.name,
            provider=self.provider_type(openai_client=client),
            profile=self.profile(model.name),
        )

    def plan(
        self,
        model: ChatModel,
        features: RunFeatures,  # noqa: ARG002
    ) -> ProviderPlan:
        return ProviderPlan(OpenAIChatModelSettings(temperature=model.temperature))


COMPATIBLE: Final[dict[str, CompatibleModels]] = {
    "groq": CompatibleModels("https://api.groq.com/openai/v1"),
    "openrouter": CompatibleModels(
        "https://openrouter.ai/api/v1",
        OpenRouterModel,
        OpenRouterProvider,
        _images_as_listed,
    ),
    "zai": CompatibleModels(
        "https://api.z.ai/api/paas/v4", ZaiModel, ZaiProvider, _by_name
    ),
    "sambanova": CompatibleModels(
        "https://api.sambanova.ai/v1", provider_type=SambaNovaProvider
    ),
    "cloudflare": CompatibleModels(None),
    "cohere": CompatibleModels("https://api.cohere.ai/compatibility/v1"),
    "ollama": CompatibleModels(
        "http://localhost:11434/v1", OllamaModel, OllamaProvider
    ),
}
