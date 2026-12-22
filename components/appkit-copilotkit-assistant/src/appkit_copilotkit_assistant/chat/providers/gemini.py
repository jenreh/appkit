"""Gemini through Google's Interactions API, without server-side storage."""

from typing import Final

from google import genai
from google.genai.types import HttpOptions, HttpRetryOptions
from pydantic_ai.capabilities import NativeTool
from pydantic_ai.models.google_interactions import (
    GoogleInteractionsModel,
    GoogleInteractionsModelSettings,
)
from pydantic_ai.native_tools import WebFetchTool, WebSearchTool
from pydantic_ai.providers.google import GoogleProvider

from appkit_copilotkit_assistant.chat.models import ChatModel
from appkit_copilotkit_assistant.chat.providers.base import ProviderPlan, RunFeatures
from appkit_copilotkit_assistant.chat.providers.gemini_skills import (
    build_skills_environment,
)

# An overloaded Gemini answers 503 with "Retry-After: 30". The SDK would wait
# for it on every attempt and the chat would hang for minutes.
_HTTP_OPTIONS: Final = HttpOptions(
    api_version="v1beta", retry_options=HttpRetryOptions(attempts=1)
)


class GeminiModels:
    def build(self, model: ChatModel) -> GoogleInteractionsModel:
        client = genai.Client(api_key=model.api_key, http_options=_HTTP_OPTIONS)
        return GoogleInteractionsModel(
            model.name, provider=GoogleProvider(client=client)
        )

    def plan(self, model: ChatModel, features: RunFeatures) -> ProviderPlan:
        settings = GoogleInteractionsModelSettings(
            temperature=model.temperature,
            google_interactions_thinking_level=(
                "medium" if "flash" in model.name.lower() else "high"
            ),
            google_interactions_thinking_summaries="auto",
        )
        search = (
            (NativeTool(WebSearchTool()), NativeTool(WebFetchTool()))
            if features.web_search
            else ()
        )
        skills = build_skills_environment(features.skills)
        if skills is None:
            return ProviderPlan(settings, search)
        settings["extra_body"] = {"environment": skills.environment}
        settings["google_interactions_native_tools"] = [skills.tool]
        return ProviderPlan(settings, search, skills.prompt)
