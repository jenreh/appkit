"""OpenAI and Azure OpenAI through the Responses API."""

from collections.abc import Iterator
from typing import Any, Final

from openai import AsyncOpenAI, Timeout
from openai.types import responses
from pydantic_ai.capabilities import NativeTool
from pydantic_ai.messages import (
    ModelResponseStreamEvent,
    NativeToolCallPart,
    NativeToolReturnPart,
)
from pydantic_ai.models.openai import (
    OpenAIResponsesModel,
    OpenAIResponsesModelSettings,
    OpenAIResponsesStreamedResponse,
)
from pydantic_ai.native_tools import WebSearchTool
from pydantic_ai.providers.openai import OpenAIProvider

from appkit_copilotkit_assistant.chat.models import ChatModel
from appkit_copilotkit_assistant.chat.providers.base import (
    ProviderPlan,
    RunFeatures,
    SkillRef,
)

# Research and shell runs may stay silent for minutes.
_TIMEOUT: Final = Timeout(600.0, connect=10.0, write=60.0, pool=10.0)
_SHELL: Final = "shell"
# Parts of another provider are shown but never sent back to OpenAI, which
# would reject a shell call it did not get in full.
_DISPLAY_ONLY: Final = "appkit"


class _ShellStream(OpenAIResponsesStreamedResponse):
    """Shows the shell steps of skills, which pydantic-ai skips."""

    def _map_output_item_added(
        self, chunk: responses.ResponseOutputItemAddedEvent
    ) -> Iterator[ModelResponseStreamEvent]:
        if chunk.item.type not in {"shell_call", "shell_call_output"}:
            yield from super()._map_output_item_added(chunk)

    def _map_output_item_done(
        self, item: responses.ResponseOutputItem
    ) -> Iterator[ModelResponseStreamEvent]:
        if item.type == "shell_call":
            part = NativeToolCallPart(
                tool_name=_SHELL,
                args={"commands": list(item.action.commands)},
                tool_call_id=item.call_id,
                provider_name=_DISPLAY_ONLY,
            )
        elif item.type == "shell_call_output":
            part = NativeToolReturnPart(
                tool_name=_SHELL,
                content="\n".join(o.stdout or o.stderr or "" for o in item.output),
                tool_call_id=item.call_id,
                provider_name=_DISPLAY_ONLY,
            )
        else:
            yield from super()._map_output_item_done(item)
            return
        yield self._parts_manager.handle_part(vendor_part_id=item.id, part=part)


class SkillAwareResponsesModel(OpenAIResponsesModel):
    @property
    def _streamed_response_cls(self) -> type[OpenAIResponsesStreamedResponse]:
        return _ShellStream


def _skills_tool(skills: tuple[SkillRef, ...]) -> dict[str, Any]:
    references = [
        {"type": "skill_reference", "skill_id": skill.remote_id} for skill in skills
    ]
    return {
        "type": "shell",
        "environment": {"type": "container_auto", "skills": references},
    }


def openai_client(model: ChatModel) -> AsyncOpenAI:
    base_url, query = model.base_url, None
    if base_url and model.on_azure:
        base_url = f"{base_url.rstrip('/')}/openai/v1"
        query = {"api-version": "preview"}
    return AsyncOpenAI(
        api_key=model.api_key,
        base_url=base_url,
        default_query=query,
        timeout=_TIMEOUT,
    )


class OpenAIModels:
    def build(self, model: ChatModel) -> OpenAIResponsesModel:
        return SkillAwareResponsesModel(
            model.name, provider=OpenAIProvider(openai_client=openai_client(model))
        )

    def plan(self, model: ChatModel, features: RunFeatures) -> ProviderPlan:
        settings = OpenAIResponsesModelSettings(
            temperature=model.temperature, thinking="medium"
        )
        if features.skills:
            settings["openai_native_tools"] = [_skills_tool(features.skills)]
            # Reasoning would be sent back without the shell call it belongs to.
            settings["openai_send_reasoning_ids"] = False
        search = (NativeTool(WebSearchTool()),) if features.web_search else ()
        return ProviderPlan(settings, search)
