"""Claude through the Anthropic API or Azure AI Foundry."""

from typing import Final

from anthropic import AsyncAnthropic, AsyncAnthropicFoundry
from pydantic_ai.capabilities import NativeTool
from pydantic_ai.models.anthropic import AnthropicModel, AnthropicModelSettings
from pydantic_ai.native_tools import WebSearchTool
from pydantic_ai.providers.anthropic import AnthropicProvider

from appkit_copilotkit_assistant.chat.models import ChatModel
from appkit_copilotkit_assistant.chat.providers.base import ProviderPlan, RunFeatures

MAX_TOKENS: Final = 32_000


class ClaudeModels:
    def build(self, model: ChatModel) -> AnthropicModel:
        client: AsyncAnthropic | AsyncAnthropicFoundry
        if model.on_azure and model.base_url:
            client = AsyncAnthropicFoundry(
                api_key=model.api_key, base_url=model.base_url
            )
        else:
            client = AsyncAnthropic(api_key=model.api_key, base_url=model.base_url)
        return AnthropicModel(
            model.name, provider=AnthropicProvider(anthropic_client=client)
        )

    def plan(self, model: ChatModel, features: RunFeatures) -> ProviderPlan:
        # "medium" becomes adaptive thinking or a token budget, as the model needs.
        settings = AnthropicModelSettings(
            max_tokens=MAX_TOKENS,
            temperature=model.temperature,
            thinking="medium",
            citations=True,
        )
        search = (NativeTool(WebSearchTool()),) if features.web_search else ()
        return ProviderPlan(settings, search)
