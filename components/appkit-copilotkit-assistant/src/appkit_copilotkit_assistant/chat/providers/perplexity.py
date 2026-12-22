"""Perplexity: chat completions that always search the web.

Perplexity puts its sources next to the message instead of into annotations.
Both hooks below rewrite a response to the OpenAI format, so pydantic-ai maps
the sources like those of any other provider.
"""

import re
from collections.abc import AsyncIterable, AsyncIterator
from typing import Any, Final

from openai import AsyncOpenAI
from openai.types import chat
from pydantic_ai.models.openai import (
    LenientChatCompletion,
    OpenAIChatModel,
    OpenAIChatModelSettings,
    OpenAIStreamedResponse,
)
from pydantic_ai.profiles.openai import OpenAIModelProfile
from pydantic_ai.providers.openai import OpenAIProvider

from appkit_copilotkit_assistant.chat.models import ChatModel
from appkit_copilotkit_assistant.chat.providers.base import ProviderPlan, RunFeatures

BASE_URL: Final = "https://api.perplexity.ai"
_MARKER: Final = re.compile(r"\[(\d+)\](?!\()")
_OPEN_MARKER: Final = re.compile(r"\[\d*\]?$")


def link_markers(text: str, urls: list[str]) -> str:
    """Turn ``[1]`` into a markdown link to the first source."""

    def link(match: re.Match[str]) -> str:
        index = int(match[1]) - 1
        if not 0 <= index < len(urls):
            return match[0]
        return f" [[{match[1]}]]({urls[index]})"

    return _MARKER.sub(link, text)


def _sources(response: Any) -> list[dict[str, str]]:
    """Url and title of the sources, in the order the markers count them."""
    results = getattr(response, "search_results", None) or []
    titles = {r.get("url"): r.get("title") for r in results if isinstance(r, dict)}
    urls = getattr(response, "citations", None) or list(titles)
    return [{"url": url, "title": titles.get(url) or url} for url in urls if url]


def _annotations(sources: list[dict[str, str]]) -> list[dict[str, Any]]:
    return [
        {"type": "url_citation", "url_citation": source | _NO_POSITION}
        for source in sources
    ]


_NO_POSITION: Final = {"start_index": 0, "end_index": 0}


class _MarkerLinker:
    """Links markers in streamed text, also when one is split over chunks."""

    def __init__(self) -> None:
        self.sources: list[dict[str, str]] = []
        self._held = ""

    def feed(self, text: str, *, last: bool) -> str:
        text = self._held + text
        self._held = ""
        if not last and (match := _OPEN_MARKER.search(text)):
            text, self._held = text[: match.start()], match[0]
        return link_markers(text, [source["url"] for source in self.sources])


class _PerplexityStream(OpenAIStreamedResponse):
    def validate_chunks(self) -> AsyncIterable[chat.ChatCompletionChunk]:
        return self._with_annotations(super().validate_chunks())

    async def _with_annotations(
        self, chunks: AsyncIterable[chat.ChatCompletionChunk]
    ) -> AsyncIterator[chat.ChatCompletionChunk]:
        linker = _MarkerLinker()
        async for chunk in chunks:
            linker.sources = _sources(chunk) or linker.sources
            for choice in chunk.choices:
                last = choice.finish_reason is not None
                delta = choice.delta
                delta.content = linker.feed(delta.content or "", last=last) or None
                if last:
                    # The SDK model keeps fields it does not declare.
                    delta.annotations = _annotations(linker.sources)
            yield chunk


class PerplexityModel(OpenAIChatModel):
    @property
    def streamed_response_cls(self) -> type[OpenAIStreamedResponse]:
        return _PerplexityStream

    def validate_completion(
        self, response: chat.ChatCompletion
    ) -> LenientChatCompletion:
        sources = _sources(response)
        payload = response.model_dump(warnings=False)
        for choice in payload["choices"]:
            message = choice["message"]
            message["content"] = link_markers(
                message["content"] or "", [source["url"] for source in sources]
            )
            message["annotations"] = _annotations(sources)
        return LenientChatCompletion.model_validate(payload)


def _search_context_size(name: str) -> str:
    return "high" if re.search(r"deep-research|reasoning", name) else "medium"


class PerplexityModels:
    def build(self, model: ChatModel) -> PerplexityModel:
        client = AsyncOpenAI(api_key=model.api_key, base_url=model.base_url or BASE_URL)
        return PerplexityModel(
            model.name,
            provider=OpenAIProvider(openai_client=client),
            # Perplexity does not know OpenAI's format for documents.
            profile=OpenAIModelProfile(supports_document_input=False),
        )

    def plan(
        self,
        model: ChatModel,
        features: RunFeatures,  # noqa: ARG002
    ) -> ProviderPlan:
        search = {"search_context_size": _search_context_size(model.name)}
        return ProviderPlan(
            OpenAIChatModelSettings(
                temperature=model.temperature,
                extra_body={"web_search_options": search},
            )
        )
