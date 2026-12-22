"""Show the web sources of an answer below it.

AG-UI has no field for citations, so they would be lost on the way to the
browser. Written into the answer as a list of links they also survive a reload,
and the model can refer to them later.
"""

from collections.abc import AsyncIterable, AsyncIterator, Iterable
from dataclasses import dataclass
from typing import Any

from pydantic_ai import RunContext
from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.messages import (
    AgentStreamEvent,
    ModelResponse,
    ModelResponsePart,
    PartEndEvent,
    PartStartEvent,
    TextPart,
    WebCitationSource,
)
from pydantic_ai.models import ModelRequestContext


def _escape(title: str) -> str:
    return " ".join(title.replace("[", "(").replace("]", ")").split())


def source_list(parts: Iterable[ModelResponsePart]) -> TextPart | None:
    """The distinct web sources of ``parts`` as a numbered list of links."""
    titles: dict[str, str] = {}
    for part in parts:
        for citation in (part.citations or []) if isinstance(part, TextPart) else []:
            for source in citation.sources:
                if isinstance(source, WebCitationSource):
                    titles.setdefault(source.url, source.title or source.url)
    if not titles:
        return None
    links = (
        f"{number}. [{_escape(title)}](<{url}>)"
        for number, (url, title) in enumerate(titles.items(), start=1)
    )
    return TextPart("\n\n---\n\n" + "\n".join(links))


@dataclass
class ShowSources(AbstractCapability[Any]):
    """Adds the source list to the live stream and to the stored answer."""

    async def after_model_request(
        self,
        ctx: RunContext[Any],  # noqa: ARG002
        *,
        request_context: ModelRequestContext,  # noqa: ARG002
        response: ModelResponse,
    ) -> ModelResponse:
        if sources := source_list(response.parts):
            response.parts = [*response.parts, sources]
        return response

    async def wrap_run_event_stream(
        self,
        ctx: RunContext[Any],  # noqa: ARG002
        *,
        stream: AsyncIterable[AgentStreamEvent],
    ) -> AsyncIterator[AgentStreamEvent]:
        ended: list[ModelResponsePart] = []
        async for event in stream:
            yield event
            if isinstance(event, PartEndEvent):
                ended.append(event.part)
        if sources := source_list(ended):
            index = len(ended)
            yield PartStartEvent(index=index, part=sources, previous_part_kind="text")
            yield PartEndEvent(index=index, part=sources)
