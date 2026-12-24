"""Generative UI agent of the generative UI demo.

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

from pydantic_ai import Agent

from appkit_copilotkit.backend.runtime import AgentRegistration
from appkit_copilotkit.ui_tools import GENERATIVE_UI_TOOL, generative_ui_toolset
from appkit_copilotkit_demo.shared.model import example_run

GENERATIVE_UI_AGENT_ID = "ui_designer"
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


def generative_ui_agent() -> Agent[None, str]:
    return Agent(
        name=GENERATIVE_UI_AGENT_ID,
        instructions=INSTRUCTIONS,
        toolsets=[generative_ui_toolset()],
    )


def generative_ui_registration() -> AgentRegistration:
    return AgentRegistration(
        agent_id=GENERATIVE_UI_AGENT_ID,
        agent=generative_ui_agent(),
        description="Designs interactive cards of mn.* components on the fly.",
        display_name="UI designer",
        prepare_run=example_run(),
    )
