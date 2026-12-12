"""Configuration for the CopilotKit runtime and components.

YAML section (example)::

    app:
      copilotkit:
        prefix: /api/copilotkit
        tool_timeout_s: 60
        conversation_store: database
        agents:
          assistant:
            model: openai:gpt-5-mini
            api_key: secret:openai-api-key
            instructions: You are a helpful assistant.
            generative_ui: true

Every value can be overridden through ``APP__COPILOTKIT__...`` env vars.
"""

import logging
from typing import Any, Literal

from pydantic import SecretStr
from pydantic_ai.models import Model, infer_model
from pydantic_ai.providers import Provider, infer_provider_class

from appkit_commons.configuration import BaseConfig
from appkit_commons.registry import service_registry
from appkit_copilotkit.constants import DEFAULT_AGENT_ID, DEFAULT_PREFIX

logger = logging.getLogger(__name__)


class CopilotKitAgentConfig(BaseConfig):
    """One LLM-backed agent created from configuration."""

    model: str
    """pydantic-ai model name, e.g. ``openai:gpt-5-mini``."""
    api_key: SecretStr | None = None
    """Provider API key; without one the provider reads its usual env var."""
    instructions: str = ""
    description: str = ""
    display_name: str | None = None
    generative_ui: bool = False
    """Give the agent the ``render_ui`` tools: it designs ``mn.*`` cards
    (forms, charts, maps, ...) on the fly. Pages draw them with
    ``ck.card_renderers([CardRenderSpec(name="render_ui")])``."""
    a2ui: bool = False
    """Give the agent the A2UI tools (``render_a2ui``): it streams declarative
    A2UI surfaces (dashboards, forms, maps) into the chat. Runs next to
    ``generative_ui``."""
    a2ui_catalogs: list[str] = []
    """Catalog ids the agent may use; empty means all bundled catalogs."""
    a2ui_format: Literal["express", "json"] = "express"


class CopilotKitConfig(BaseConfig):
    enabled: bool = True
    prefix: str = DEFAULT_PREFIX
    """Router prefix on the backend (no ``frontend_path``)."""
    default_agent_id: str = DEFAULT_AGENT_ID
    tool_timeout_s: float = 60
    """How long the browser waits for a frontend tool result."""
    keep_alive_s: float = 15
    """Interval of SSE keep-alive comments while a stream is idle."""
    conversation_store: Literal["none", "memory", "database"] = "memory"
    """Where thread history lives: nowhere, in process memory (lost on restart)
    or in the app database (needs the ``copilotkit_conversations`` tables)."""
    agents: dict[str, CopilotKitAgentConfig] = {}


def copilotkit_config() -> CopilotKitConfig:
    """The registered config, or the defaults when the app configured none."""
    registry = service_registry()
    if registry.has(CopilotKitConfig):
        return registry.get(CopilotKitConfig)
    return CopilotKitConfig()


def build_model(config: CopilotKitAgentConfig) -> Model:
    """Create the pydantic-ai model, passing the configured API key if any."""
    if config.api_key is None:
        return infer_model(config.model)
    api_key = config.api_key.get_secret_value()

    def provider_factory(name: str) -> Provider[Any]:
        return infer_provider_class(name)(api_key=api_key)

    return infer_model(config.model, provider_factory=provider_factory)
