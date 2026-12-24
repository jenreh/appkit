"""Wiring of the demo agents into the app's CopilotKit runtime."""

import logging

from appkit_copilotkit.backend.runtime import AgentRegistry
from appkit_copilotkit.configuration import CopilotKitConfig
from appkit_copilotkit_demo.catalog import DEMOS

logger = logging.getLogger(__name__)


def register_demo_agents(registry: AgentRegistry, config: CopilotKitConfig) -> None:
    """Register the agent of every demo that ``config`` does not replace."""
    for demo in DEMOS:
        if demo.configurable and demo.agent_id in config.agents:
            logger.info("Demo %s uses the configured agent", demo.agent_id)
            continue
        registry.register(demo.registration())
