"""Generative UI agent for the CopilotKit examples page.

The agent designs cards of ``mn.*`` components on the fly with the
``render_ui`` tools of ``appkit_copilotkit.ui_tools``: forms, charts, maps,
tables, buttons and quick replies. A form submission comes back as the next
user message, and the agent answers it.

An agent with the same id in the configuration replaces this one::

    app:
      copilotkit:
        agents:
          ui_designer:
            model: openai:gpt-5-mini
            api_key: secret:openai-api-key
            generative_ui: true
"""

import logging

from pydantic_ai import Agent

from appkit_copilotkit.backend.runtime import AgentRegistration, AgentRegistry
from appkit_copilotkit.configuration import CopilotKitConfig
from appkit_copilotkit.ui_tools import GENERATIVE_UI_TOOL, generative_ui_toolset

from app.copilotkit_model import example_run

logger = logging.getLogger(__name__)

GENUI_AGENT_ID = "ui_designer"
MAP_EXAMPLE = """\
{"type": "box", "props": {"h": 260}, "children": [
  {"type": "map", "props": {"center": [9.99, 53.55], "zoom": 12}, "children": [
    {"type": "map.marker", "props": {"longitude": 9.98, "latitude": 53.54},
     "children": [
       {"type": "marker.content"},
       {"type": "marker.tooltip", "children": ["Elbphilharmonie"]}]}]}]}"""
INSTRUCTIONS = f"""\
You design interactive cards for a demo page. Answer in the language of the
user's latest message.
- Answer every request that a card can show with {GENERATIVE_UI_TOOL}: forms,
  charts, tables, maps, comparisons, choices. Build exactly what was asked for.
- When you have no real data, use plausible example data and call it example
  data on the card.
- When the user submits a form, confirm the values in one or two sentences, or
  show the next card if the task needs another step. Nothing is really booked
  or sent, so do not claim that.
- A map with a pin looks like this; add one marker per place:
{MAP_EXAMPLE}"""


def genui_agent() -> Agent[None, str]:
    return Agent(
        name=GENUI_AGENT_ID,
        instructions=INSTRUCTIONS,
        toolsets=[generative_ui_toolset()],
    )


def register_genui_agent(registry: AgentRegistry, config: CopilotKitConfig) -> bool:
    """Register the agent unless the config defines another one."""
    if GENUI_AGENT_ID in config.agents:
        logger.info("Generative UI tab uses the configured agent %s", GENUI_AGENT_ID)
        return False
    registry.register(
        AgentRegistration(
            agent_id=GENUI_AGENT_ID,
            agent=genui_agent(),
            description="Designs interactive cards of mn.* components on the fly.",
            display_name="UI designer",
            prepare_run=example_run(),
        )
    )
    return True
