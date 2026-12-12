"""Service-registry wiring: shared agent registry and configured agents."""

import logging

from pydantic_ai import Agent
from pydantic_ai.conversation_store import (
    ConversationStore,
    InMemoryConversationStore,
)

from appkit_commons.registry import service_registry
from appkit_copilotkit.a2ui_tools import a2ui_toolset
from appkit_copilotkit.backend.runtime.registry import AgentRegistration, AgentRegistry
from appkit_copilotkit.backend.runtime.sql_store import SqlConversationStore
from appkit_copilotkit.configuration import (
    CopilotKitAgentConfig,
    CopilotKitConfig,
    build_model,
)
from appkit_copilotkit.ui_tools import generative_ui_toolset

logger = logging.getLogger(__name__)


def agent_registry() -> AgentRegistry:
    """The app-wide ``AgentRegistry`` from the service registry (created once)."""
    registry = service_registry()
    if not registry.has(AgentRegistry):
        registry.register(AgentRegistry())
    return registry.get(AgentRegistry)


def configured_agent(agent_id: str, config: CopilotKitAgentConfig) -> AgentRegistration:
    """Build a plain chat agent from one ``agents`` entry of the config."""
    model = build_model(config) if config.api_key is not None else config.model
    toolsets = []
    if config.generative_ui:
        toolsets.append(generative_ui_toolset())
    if config.a2ui:
        toolsets.append(a2ui_toolset(config.a2ui_catalogs, fmt=config.a2ui_format))
    agent: Agent[None, str] = Agent(
        model,
        instructions=config.instructions or None,
        name=agent_id,
        toolsets=toolsets or None,
        defer_model_check=True,
    )
    return AgentRegistration(
        agent_id=agent_id,
        agent=agent,
        description=config.description,
        display_name=config.display_name,
        a2ui=config.a2ui,
        a2ui_catalogs=tuple(config.a2ui_catalogs),
        a2ui_format=config.a2ui_format,
    )


def register_configured_agents(
    registry: AgentRegistry, config: CopilotKitConfig
) -> int:
    """Register every configured agent; returns how many were added."""
    for agent_id, agent_config in config.agents.items():
        registry.register(configured_agent(agent_id, agent_config))
    if config.agents:
        logger.info("Registered %d configured CopilotKit agents", len(config.agents))
    return len(config.agents)


def conversation_store(config: CopilotKitConfig) -> ConversationStore | None:
    """The thread-history store ``config.conversation_store`` selects."""
    match config.conversation_store:
        case "database":
            return SqlConversationStore()
        case "memory":
            return InMemoryConversationStore()
        case "none":
            return None
