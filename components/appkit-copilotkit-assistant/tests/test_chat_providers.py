"""Every provider is driven offline: requests are captured, answers scripted."""

import base64
import io
import json
import zipfile
from collections.abc import Callable, Iterator
from dataclasses import replace
from typing import Any

import httpx2
import pytest
from anthropic import AsyncAnthropicFoundry
from pydantic_ai import Agent
from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    PartDeltaEvent,
    TextPart,
    TextPartDelta,
)
from pydantic_ai.models import Model
from pydantic_ai.models.function import AgentInfo, FunctionModel

from appkit_copilotkit_assistant.chat.models import PROVIDER_TYPES, ChatModel
from appkit_copilotkit_assistant.chat.providers import (
    PROVIDERS,
    RunFeatures,
    SkillRef,
    language_model,
    plan_provider,
)
from appkit_copilotkit_assistant.chat.providers.gemini_skills import (
    MAX_INLINE_BYTES,
    build_skills_environment,
)
from appkit_copilotkit_assistant.chat.providers.perplexity import _MarkerLinker
from appkit_copilotkit_assistant.chat.providers.whole_answer import WholeAnswerModel
from appkit_copilotkit_assistant.chat.sources import ShowSources
from appkit_copilotkit_assistant.runtime import RunRejectedError


def chat_model(provider: str, name: str = "m", **values: Any) -> ChatModel:
    values = {"api_key": "key", **values}
    return ChatModel(
        model_id=f"{provider}-1", label="M", name=name, provider=provider, **values
    )


def bundle(size: int = 1) -> bytes:
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr("demo/SKILL.md", "---\nname: demo\ndescription: d\n---\n")
        archive.writestr("demo/data.txt", "x" * size)
    return data.getvalue()


SKILL = SkillRef("demo", "A demo", "skill_1", bundle())


class Wire:
    """Answers every request with ``body`` and keeps what was sent."""

    def __init__(self, body: Any, *, stream: bool = True) -> None:
        self.requests: list[tuple[str, dict[str, Any]]] = []
        self._body = self._sse(body) if stream else json.dumps(body)
        self._type = "text/event-stream" if stream else "application/json"

    @staticmethod
    def _sse(events: list[dict[str, Any]]) -> str:
        lines = (
            f"event: {event.get('type', 'message')}\ndata: {json.dumps(event)}\n\n"
            for event in events
        )
        return "".join(lines) + "data: [DONE]\n\n"

    def client(self) -> httpx2.AsyncClient:
        def answer(request: httpx2.Request) -> httpx2.Response:
            self.requests.append((str(request.url), json.loads(request.content)))
            return httpx2.Response(
                200, content=self._body, headers={"content-type": self._type}
            )

        return httpx2.AsyncClient(transport=httpx2.MockTransport(answer))


@pytest.fixture
def connect(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[Callable[[ChatModel, Wire], Model]]:
    """Builds the real model of a row, with its network replaced."""

    def build(model: ChatModel, wire: Wire) -> Model:
        language_model.cache_clear()
        built = language_model(model)
        inner = built.wrapped if isinstance(built, WholeAnswerModel) else built
        client = inner.client.with_options(http_client=wire.client(), max_retries=0)
        monkeypatch.setattr(inner.provider, "_client", client)
        return built

    yield build
    language_model.cache_clear()


async def run(model: Model, chat: ChatModel, features: RunFeatures) -> tuple[str, Any]:
    plan = plan_provider(chat, features)
    agent = Agent(capabilities=[ShowSources()])
    live = ""
    async with agent.iter(
        "hi",
        model=model,
        model_settings=plan.settings,
        capabilities=plan.capabilities,
        instructions=plan.instructions,
    ) as agent_run:
        async for node in agent_run:
            if not Agent.is_model_request_node(node):
                continue
            async with node.stream(agent_run.ctx) as stream:
                async for event in stream:
                    match event:
                        case PartDeltaEvent(delta=TextPartDelta(content_delta=text)):
                            live += text
                        case _ if hasattr(event, "part") and event.event_kind == (
                            "part_start"
                        ):
                            part = event.part
                            live += part.content if isinstance(part, TextPart) else ""
    return live, agent_run.result


OPENAI_RESPONSE = {
    "id": "resp_1",
    "object": "response",
    "created_at": 1,
    "model": "gpt-5",
    "output": [],
    "parallel_tool_calls": True,
    "tool_choice": "auto",
    "tools": [],
    "status": "completed",
    "usage": {
        "input_tokens": 3,
        "output_tokens": 2,
        "total_tokens": 5,
        "input_tokens_details": {"cached_tokens": 0},
        "output_tokens_details": {"reasoning_tokens": 0},
    },
}
SHELL_CALL = {
    "id": "sh_1",
    "type": "shell_call",
    "call_id": "c1",
    "status": "completed",
    "action": {"commands": ["ls"], "timeout_ms": None, "max_output_length": None},
    "environment": None,
}
SHELL_OUTPUT = {
    "id": "so_1",
    "type": "shell_call_output",
    "call_id": "c1",
    "status": "completed",
    "max_output_length": None,
    "output": [
        {"stdout": "a.txt", "stderr": "", "outcome": {"type": "exit", "exit_code": 0}}
    ],
}


def openai_events(*items: dict[str, Any]) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = [
        {"type": "response.created", "response": OPENAI_RESPONSE, "sequence_number": 0}
    ]
    for index, item in enumerate(items):
        place = {"output_index": index, "item": item, "sequence_number": 1}
        events.append({"type": "response.output_item.added", **place})
        events.append({"type": "response.output_item.done", **place})
    text = {"output_index": len(items), "content_index": 0, "item_id": "msg_1"}
    events.append(
        {
            "type": "response.output_text.delta",
            "delta": "Hallo",
            "logprobs": [],
            "sequence_number": 3,
            **text,
        }
    )
    done = {**OPENAI_RESPONSE, "output": list(items)}
    events.append(
        {"type": "response.completed", "response": done, "sequence_number": 4}
    )
    return events


async def test_openai_request_and_answer(connect: Callable[..., Model]) -> None:
    wire = Wire(openai_events())
    chat = chat_model("openai", "gpt-5")

    live, result = await run(connect(chat, wire), chat, RunFeatures(web_search=True))

    url, body = wire.requests[0]
    assert url == "https://api.openai.com/v1/responses"
    assert body["reasoning"]["effort"] == "medium"
    assert [tool["type"] for tool in body["tools"]] == ["web_search"]
    assert live == result.output == "Hallo"
    assert result.usage.input_tokens == 3


async def test_openai_on_azure_uses_the_v1_address(
    connect: Callable[..., Model],
) -> None:
    wire = Wire(openai_events())
    chat = chat_model("openai", on_azure=True, base_url="https://res.example/")

    await run(connect(chat, wire), chat, RunFeatures())

    assert wire.requests[0][0] == (
        "https://res.example/openai/v1/responses?api-version=preview"
    )


async def test_openai_skills_show_their_shell_steps(
    connect: Callable[..., Model],
) -> None:
    wire = Wire(openai_events(SHELL_CALL, SHELL_OUTPUT))
    chat = chat_model("openai", "gpt-5")
    model = connect(chat, wire)

    _, result = await run(model, chat, RunFeatures(skills=(SKILL,)))

    skill = {"type": "skill_reference", "skill_id": "skill_1"}
    assert wire.requests[0][1]["tools"] == [
        {
            "type": "shell",
            "environment": {"type": "container_auto", "skills": [skill]},
        }
    ]
    call, returned, _ = result.response.parts
    assert call.args == {"commands": ["ls"]}
    assert returned.content == "a.txt"

    # The next turn must not send the steps back.
    history = result.all_messages()
    async with Agent(model).run_stream("next", message_history=history) as second:
        await second.get_output()
    sent = [item.get("type") for item in wire.requests[1][1]["input"]]
    assert not {"shell_call", "shell_call_output"} & set(sent)


async def test_claude_request(connect: Callable[..., Model]) -> None:
    message = {
        "id": "m",
        "type": "message",
        "role": "assistant",
        "model": "claude",
        "content": [],
        "stop_reason": None,
        "stop_sequence": None,
        "usage": {"input_tokens": 1, "output_tokens": 0},
    }
    block = {"type": "text", "text": ""}
    delta = {"type": "text_delta", "text": "ok"}
    end = {"stop_reason": "end_turn", "stop_sequence": None}
    wire = Wire(
        [
            {"type": "message_start", "message": message},
            {"type": "content_block_start", "index": 0, "content_block": block},
            {"type": "content_block_delta", "index": 0, "delta": delta},
            {"type": "content_block_stop", "index": 0},
            {"type": "message_delta", "delta": end, "usage": {"output_tokens": 1}},
            {"type": "message_stop"},
        ]
    )
    chat = chat_model("claude", "claude-sonnet-4-5")

    live, _ = await run(connect(chat, wire), chat, RunFeatures(web_search=True))

    url, body = wire.requests[0]
    assert url.startswith("https://api.anthropic.com/v1/messages")
    assert body["max_tokens"] == 32_000
    assert body["thinking"]["type"] == "enabled"
    assert body["tools"][0]["name"] == "web_search"
    assert live == "ok"


def test_claude_on_azure_uses_foundry() -> None:
    chat = chat_model("claude", on_azure=True, base_url="https://res.example/anthropic")
    client = language_model(chat).client
    assert isinstance(client, AsyncAnthropicFoundry)
    assert str(client.base_url).startswith("https://res.example/anthropic")


@pytest.mark.parametrize(
    ("name", "level"), [("gemini-3-flash", "medium"), ("p", "high")]
)
def test_gemini_thinks_less_on_flash(name: str, level: str) -> None:
    plan = plan_provider(chat_model("gemini", name), RunFeatures(web_search=True))
    settings: dict[str, Any] = {**plan.settings}
    assert settings["google_interactions_thinking_level"] == level
    assert len(plan.capabilities) == 2


def test_gemini_does_not_retry() -> None:
    client = language_model(chat_model("gemini", "gemini-3-flash")).client
    options = client._api_client._http_options
    assert options.retry_options.attempts == 1
    assert options.api_version == "v1beta"


def test_gemini_mounts_skills() -> None:
    plan = plan_provider(chat_model("gemini"), RunFeatures(skills=(SKILL,)))
    settings: dict[str, Any] = {**plan.settings}
    sources = settings["extra_body"]["environment"]["sources"]
    assert sources[0]["target"] == ".agents/skills/demo/SKILL.md"
    assert base64.b64decode(sources[0]["content"]).startswith(b"---")
    assert settings["google_interactions_native_tools"] == [{"type": "code_execution"}]
    assert "demo: A demo" in (plan.instructions or "")


def test_gemini_skills_are_limited() -> None:
    assert build_skills_environment([replace(SKILL, bundle=None)]) is None
    with pytest.raises(RunRejectedError, match="too large"):
        build_skills_environment([replace(SKILL, bundle=bundle(MAX_INLINE_BYTES + 1))])


def pplx_chunk(text: str, finish: str | None = None, **extra: Any) -> dict[str, Any]:
    choice = {"index": 0, "delta": {"content": text}, "finish_reason": finish}
    return {
        "id": "c",
        "object": "chat.completion.chunk",
        "created": 1,
        "model": "sonar",
        "choices": [choice],
        **extra,
    }


SEARCH = {
    "citations": ["https://a.example", "https://b.example"],
    "search_results": [{"title": "Seite [A]", "url": "https://a.example"}],
}
SOURCE_LIST = (
    "\n\n---\n\n1. [Seite (A)](<https://a.example>)"
    "\n2. [https://b.example](<https://b.example>)"
)


async def test_perplexity_links_and_lists_its_sources(
    connect: Callable[..., Model],
) -> None:
    wire = Wire(
        [pplx_chunk("Blau [", **SEARCH), pplx_chunk("1]."), pplx_chunk("", "stop")]
    )
    chat = chat_model("perplexity", "sonar-deep-research")

    live, result = await run(connect(chat, wire), chat, RunFeatures())

    url, body = wire.requests[0]
    assert url == "https://api.perplexity.ai/chat/completions"
    assert body["web_search_options"] == {"search_context_size": "high"}
    assert live == f"Blau  [[1]](https://a.example).{SOURCE_LIST}"
    assert "".join(part.content for part in result.response.parts) == live


async def test_perplexity_without_streaming(connect: Callable[..., Model]) -> None:
    message = {"role": "assistant", "content": "Blau [2]"}
    answer = {
        "id": "c",
        "object": "chat.completion",
        "created": 1,
        "model": "sonar",
        "choices": [{"index": 0, "finish_reason": "stop", "message": message}],
        **SEARCH,
    }
    chat = chat_model("perplexity", "sonar", stream=False)

    live, _ = await run(connect(chat, Wire(answer, stream=False)), chat, RunFeatures())

    assert live == f"Blau  [[2]](https://b.example){SOURCE_LIST}"


def test_an_unfinished_marker_is_not_lost() -> None:
    linker = _MarkerLinker()
    assert linker.feed("see [1", last=False) == "see "
    assert linker.feed("", last=True) == "[1"


async def test_placeholder_needs_no_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "appkit_copilotkit_assistant.chat.providers.lorem_ipsum.WORD_DELAY_S", 0
    )
    chat = chat_model("lorem_ipsum", api_key=None, stream=False)
    live, result = await run(language_model(chat), chat, RunFeatures())
    assert len(live) > 100
    assert result.response.thinking


def test_a_changed_row_gets_a_new_client() -> None:
    chat = chat_model("openai")
    assert language_model(chat) is language_model(replace(chat))
    assert language_model(chat) is not language_model(replace(chat, api_key="new"))


def test_an_unknown_provider_is_refused() -> None:
    with pytest.raises(RunRejectedError) as error:
        language_model(chat_model("nope"))
    assert error.value.code == "model_unavailable"


async def test_whole_answer_model_does_not_stream() -> None:
    def answer(_messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        return ModelResponse(parts=[TextPart("ganz")])

    chat = chat_model("lorem_ipsum")
    model = WholeAnswerModel(FunctionModel(answer))
    live, _ = await run(model, chat, RunFeatures())
    assert live == "ganz"


def test_only_models_of_known_providers_are_usable() -> None:
    assert set(PROVIDERS) == PROVIDER_TYPES
    assert not chat_model("openai_skills", "gpt-5").usable
