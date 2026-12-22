"""The providers with a free tier, all behind an OpenAI-compatible endpoint."""

from collections.abc import Iterator
from typing import Any

import httpx2
import pytest
from pydantic_ai import Agent
from pydantic_ai.models import Model

from appkit_assistant.components.ai_model_dialogs import (
    KNOWN_ICONS,
    KNOWN_PROCESSOR_TYPES,
    PROCESSOR_DEFAULT_ICONS,
)
from appkit_copilotkit_assistant.chat.models import PROVIDER_TYPES, ChatModel
from appkit_copilotkit_assistant.chat.providers import (
    RunFeatures,
    language_model,
    plan_provider,
)

ACCOUNT_URL = "https://api.cloudflare.com/client/v4/accounts/abc/ai/v1"
ENDPOINTS = [
    ("groq", None, "https://api.groq.com/openai/v1"),
    ("openrouter", None, "https://openrouter.ai/api/v1"),
    ("zai", None, "https://api.z.ai/api/paas/v4"),
    ("sambanova", None, "https://api.sambanova.ai/v1"),
    ("cohere", None, "https://api.cohere.ai/compatibility/v1"),
    ("ollama", None, "http://localhost:11434/v1"),
    ("cloudflare", ACCOUNT_URL, ACCOUNT_URL),
]
ANSWER = {
    "id": "c",
    "object": "chat.completion",
    "created": 1,
    "model": "m",
    "provider": "test",
    "choices": [
        {
            "index": 0,
            "finish_reason": "stop",
            "native_finish_reason": "stop",
            "message": {"role": "assistant", "content": "Hallo"},
        }
    ],
    "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
}


def chat_model(provider: str, name: str = "m", **values: Any) -> ChatModel:
    values = {"api_key": "key", **values}
    return ChatModel(f"{provider}-1", "M", name, provider, **values)


def built(provider: str, name: str = "m", **values: Any) -> Model:
    return language_model(chat_model(provider, name, **values))


@pytest.fixture(autouse=True)
def fresh_clients() -> Iterator[None]:
    language_model.cache_clear()
    yield
    language_model.cache_clear()


@pytest.mark.parametrize(("provider", "base_url", "endpoint"), ENDPOINTS)
async def test_request(
    provider: str,
    base_url: str | None,
    endpoint: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requests: list[httpx2.Request] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        requests.append(request)
        return httpx2.Response(200, json=ANSWER)

    # OpenRouter takes names with a vendor only.
    chat = chat_model(provider, "openrouter/free", base_url=base_url, temperature=0.3)
    model = language_model(chat)
    client = httpx2.AsyncClient(transport=httpx2.MockTransport(answer))
    monkeypatch.setattr(
        model.provider, "_client", model.client.with_options(http_client=client)
    )
    agent = Agent(model, tools=[lookup])

    result = await agent.run(
        "hi", model_settings=plan_provider(chat, RunFeatures()).settings
    )

    assert result.output == "Hallo"
    [request] = requests
    assert str(request.url) == f"{endpoint}/chat/completions"
    assert request.headers["authorization"] == "Bearer key"
    assert b'"temperature":0.3' in request.content
    assert b'"name":"lookup"' in request.content


def lookup(word: str) -> str:
    """Look a word up."""
    return word


@pytest.mark.parametrize(
    ("provider", "name", "sees_images"),
    [
        ("groq", "openai/gpt-oss-120b", False),
        ("groq", "qwen/qwen3.8-27b", True),
        ("sambanova", "gemma-4-31B-it", True),
        ("sambanova", "gpt-oss-120b", False),
        ("cloudflare", "@cf/google/gemma-4-26b-a4b-it", True),
        ("zai", "glm-4.7-flash", False),
        ("zai", "glm-4.6v-flash", True),
        ("cohere", "command-a-03-2025", False),
        ("openrouter", "google/gemma-4-31b-it:free", True),
        ("openrouter", "nvidia/nemotron-3-ultra-550b-a55b:free", False),
    ],
)
def test_only_vision_models_get_images(
    provider: str, name: str, sees_images: bool
) -> None:
    profile = built(provider, name, base_url=ACCOUNT_URL).profile
    assert profile.get("supports_image_input", True) is sees_images
    assert profile.get("supports_document_input", True) is False
    assert profile.get("supports_tools", True) is True


def test_ollama_needs_no_key() -> None:
    chat = chat_model("ollama", api_key=None)
    assert chat.usable
    assert language_model(chat).client.api_key


def test_cloudflare_needs_the_address_of_the_account() -> None:
    assert not chat_model("cloudflare").usable
    assert chat_model("cloudflare", base_url=ACCOUNT_URL).usable


def test_hosted_providers_need_a_key() -> None:
    hosted = [provider for provider, *_ in ENDPOINTS if provider != "ollama"]
    assert not any(
        chat_model(p, api_key=None, base_url=ACCOUNT_URL).usable for p in hosted
    )


def test_the_admin_form_offers_every_provider() -> None:
    assert {entry["value"] for entry in KNOWN_PROCESSOR_TYPES} == PROVIDER_TYPES
    assert set(PROCESSOR_DEFAULT_ICONS) == PROVIDER_TYPES
    icons = {entry["value"] for entry in KNOWN_ICONS}
    assert set(PROCESSOR_DEFAULT_ICONS.values()) <= icons
