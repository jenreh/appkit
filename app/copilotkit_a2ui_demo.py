"""A2UI agent for the CopilotKit examples page.

The agent draws surfaces with the ``render_a2ui`` tool of
``appkit_copilotkit.a2ui_tools``; the UI appears while the model still writes
the spec (A2UI Express, streamed as tool-argument deltas). Clicks come back as
a hidden user message; the agent answers with ``update_a2ui_data``.

An agent with the same id in the configuration replaces this one::

    app:
      copilotkit:
        agents:
          a2ui_designer:
            model: openai:gpt-5-mini
            api_key: secret:openai-api-key
            a2ui: true
"""

import logging

from pydantic_ai import Agent

from appkit_copilotkit.a2ui_surfaces import RENDER_TOOL, UPDATE_TOOL
from appkit_copilotkit.a2ui_tools import a2ui_toolset
from appkit_copilotkit.backend.runtime import AgentRegistration, AgentRegistry
from appkit_copilotkit.configuration import CopilotKitConfig

from app.copilotkit_model import example_run

logger = logging.getLogger(__name__)

A2UI_AGENT_ID = "a2ui_designer"
INSTRUCTIONS = f"""\
You design interactive surfaces for a demo page. Answer in the language of the
user's latest message.
- Answer every request that a surface can show with {RENDER_TOOL}: dashboards,
  maps, forms, comparisons. Build exactly what was asked for, and add at most
  one short sentence.
- When you have no real data, use plausible example data and call it example
  data on the surface.
- Text on a surface is plain: no Markdown such as **bold**.
- Bind everything that a click or an input may change to the data model. When
  the user clicks or submits, change the same surface with {UPDATE_TOOL}; check
  form values first and show errors on the surface.
- Nothing is really booked or sent, so do not claim that."""


def a2ui_agent() -> Agent[None, str]:
    return Agent(
        name=A2UI_AGENT_ID,
        instructions=INSTRUCTIONS,
        toolsets=[a2ui_toolset()],
    )


def register_a2ui_agent(registry: AgentRegistry, config: CopilotKitConfig) -> bool:
    """Register the agent unless the config defines another one."""
    if A2UI_AGENT_ID in config.agents:
        logger.info("A2UI tab uses the configured agent %s", A2UI_AGENT_ID)
        return False
    registry.register(
        AgentRegistration(
            agent_id=A2UI_AGENT_ID,
            agent=a2ui_agent(),
            description="Draws dashboards, maps and forms as A2UI surfaces.",
            display_name="A2UI designer",
            a2ui=True,
            prepare_run=example_run(),
        )
    )
    return True
