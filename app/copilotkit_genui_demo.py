"""Generative UI agent for the CopilotKit examples page.

An agent designs cards of ``mn.*`` components on the fly with the
``render_ui`` tools of ``appkit_copilotkit.ui_tools``: forms, charts, maps,
tables, buttons and quick replies. A form submission comes back as the next
user message, and the agent answers it.

With a real LLM, configure the agent (it then replaces the scripted one)::

    app:
      copilotkit:
        agents:
          ui_designer:
            model: openai:gpt-5-mini
            api_key: secret:openai-api-key
            generative_ui: true

Without it, a scripted ``FunctionModel`` writes the same kind of JSON specs a
model would: "form" / "chart" / "map" / "choices" (English or German).
"""

import logging
import re
from collections.abc import AsyncIterator
from typing import Any

from pydantic_ai import Agent
from pydantic_ai.messages import ModelMessage, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel

from appkit_copilotkit import is_card
from appkit_copilotkit.backend.runtime import AgentRegistration, AgentRegistry
from appkit_copilotkit.configuration import CopilotKitConfig
from appkit_copilotkit.ui_tools import GENERATIVE_UI_TOOL, generative_ui_toolset

from app.copilotkit_demo import last_request, stream_words, tool_call, user_text

logger = logging.getLogger(__name__)

GENUI_AGENT_ID = "ui_designer"
WORD_DELAY_S = 0.02

_FORM = re.compile(r"form|book|buch|reserv|anmeld|regist")
_CHART = re.compile(r"chart|diagram|graph|umsatz|sales|revenue")
_MAP = re.compile(r"\bmap\b|karte|where|wo\b|city|stadt|route|trip|reise")


def _node(
    type_: str, *children: Any, action: dict[str, str] | None = None, **props: Any
) -> dict[str, Any]:
    node: dict[str, Any] = {"type": type_, "props": props, "children": list(children)}
    if action is not None:
        node["action"] = action
    return node


def _header(icon: str, title: str, color: str = "blue") -> dict[str, Any]:
    return _node(
        "group",
        _node(
            "theme_icon",
            _node("icon", icon, size=18),
            variant="light",
            size="lg",
            color=color,
        ),
        _node("title", title, order=4),
        gap="sm",
    )


def _card(*children: Any) -> dict[str, Any]:
    return _node("card", *children, with_border=True, padding="md", radius="md")


def form_spec() -> dict[str, Any]:
    return _card(
        _header("calendar-plus", "Book a meeting room"),
        _node(
            "stack",
            _node("text_input", name="name", label="Name", required=True),
            _node(
                "date_input",
                name="date",
                label="Date",
                required=True,
                value_format="YYYY-MM-DD",
            ),
            _node(
                "select",
                name="room",
                label="Room",
                data=["Berlin", "Hamburg", "Munich"],
                default_value="Berlin",
            ),
            _node(
                "number_input",
                name="people",
                label="People",
                min=1,
                max=20,
                default_value=4,
            ),
            _node("switch", name="catering", label="Catering"),
            _node(
                "group",
                _node(
                    "button",
                    "Not now",
                    variant="default",
                    action={"kind": "message", "message": "Not now, thanks."},
                ),
                _node(
                    "button",
                    "Book",
                    left_section=_node("icon", "send", size=16),
                    action={"kind": "submit", "message": "Room booking"},
                ),
                justify="flex-end",
            ),
            gap="sm",
            mt="sm",
        ),
    )


def chart_spec() -> dict[str, Any]:
    months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun"]
    rows = [
        {"month": m, "2025": 40 + i * 7, "2024": 35 + i * 5}
        for i, m in enumerate(months)
    ]
    return _card(
        _header("chart-column", "Revenue, first half-year", "teal"),
        _node(
            "group",
            _node("badge", "+18 % vs. 2024", color="teal", variant="light"),
            _node("text", "in thousand euros", size="sm", c="dimmed"),
            mt="xs",
        ),
        _node(
            "bar_chart",
            h=220,
            mt="md",
            data=rows,
            data_key="month",
            series=[
                {"name": "2025", "color": "teal.6"},
                {"name": "2024", "color": "gray.4"},
            ],
            with_legend=True,
        ),
        _node(
            "group",
            _node(
                "button",
                "Show as line chart",
                variant="light",
                size="xs",
                action={"kind": "message", "message": "Show it as a line chart"},
            ),
            _node(
                "button",
                "Break down by region",
                variant="light",
                size="xs",
                action={"kind": "message", "message": "Break it down by region"},
            ),
            mt="sm",
        ),
    )


def map_spec() -> dict[str, Any]:
    sights = [
        ("Elbphilharmonie", 9.9841, 53.5413),
        ("Speicherstadt", 9.9937, 53.5436),
        ("Planten un Blomen", 9.9822, 53.5615),
    ]
    return _card(
        _header("map-pin", "Hamburg: three sights", "grape"),
        _node(
            "box",
            _node(
                "map",
                *(
                    _node(
                        "map.marker",
                        _node("marker.content"),
                        _node("marker.tooltip", name),
                        longitude=lng,
                        latitude=lat,
                    )
                    for name, lng, lat in sights
                ),
                center=[9.99, 53.55],
                zoom=12,
            ),
            h=260,
            mt="sm",
        ),
        _node(
            "list_",
            *(_node("list_.item", name) for name, _, _ in sights),
            size="sm",
            mt="sm",
        ),
    )


def choices_spec() -> dict[str, Any]:
    return _card(
        _header("sparkles", "What should I build?", "violet"),
        _node(
            "text",
            "Each answer is a card the agent designs from mn.* components.",
            size="sm",
            c="dimmed",
            mt="xs",
        ),
        _node(
            "group",
            *(
                _node(
                    "button",
                    label,
                    variant="light",
                    left_section=_node("icon", icon, size=16),
                    action={"kind": "message", "message": message},
                )
                for label, icon, message in (
                    ("A form", "clipboard-list", "Show me a booking form"),
                    ("A chart", "chart-column", "Show me a revenue chart"),
                    ("A map", "map", "Show me sights in Hamburg on a map"),
                )
            ),
            mt="sm",
        ),
    )


def spec_for(text: str) -> tuple[dict[str, Any], str]:
    """The example spec (and its summary) a request asks for."""
    if _FORM.search(text):
        return form_spec(), "Room booking form"
    if _CHART.search(text):
        return chart_spec(), "Revenue chart, first half-year"
    if _MAP.search(text):
        return map_spec(), "Map of three sights in Hamburg"
    return choices_spec(), "Choice of example cards"


def reply_to_submission(text: str) -> str | None:
    """A confirmation for a submitted form ("Heading:", then "- label: value")."""
    lines = text.strip().splitlines()
    values = [line for line in lines[1:] if line.startswith("- ")]
    if not lines or not lines[0].endswith(":") or len(values) != len(lines) - 1:
        return None
    heading = lines[0].removesuffix(":").strip()
    return f"Thanks, I received your {heading.lower()} with {len(values)} values."


async def scripted_genui_stream(
    messages: list[ModelMessage], _info: AgentInfo
) -> AsyncIterator[str | dict[int, DeltaToolCall]]:
    """Answer a request with an example card, a submission with text."""
    last = messages[-1] if messages else None
    for part in getattr(last, "parts", []):
        if isinstance(part, ToolReturnPart) and part.tool_name == GENERATIVE_UI_TOOL:
            text = (
                "Here you go."
                if is_card(part.content)
                else f"The card failed: {part.content}"
            )
            async for chunk in stream_words(text, WORD_DELAY_S):
                yield chunk
            return
    request = last_request(messages)
    text = user_text(request) if request is not None else ""
    confirmation = reply_to_submission(text)
    if confirmation is not None:
        async for chunk in stream_words(confirmation, WORD_DELAY_S):
            yield chunk
        return
    spec, summary = spec_for(text.lower())
    yield tool_call(GENERATIVE_UI_TOOL, spec=spec, summary=summary)


def genui_agent() -> Agent[None, str]:
    return Agent(
        FunctionModel(stream_function=scripted_genui_stream),
        name=GENUI_AGENT_ID,
        toolsets=[generative_ui_toolset()],
    )


def register_genui_agent(registry: AgentRegistry, config: CopilotKitConfig) -> bool:
    """Register the scripted agent unless the config defines a real one."""
    if GENUI_AGENT_ID in config.agents:
        logger.info("Generative UI tab uses the configured agent %s", GENUI_AGENT_ID)
        return False
    registry.register(
        AgentRegistration(
            agent_id=GENUI_AGENT_ID,
            agent=genui_agent(),
            description="Designs interactive cards of mn.* components on the fly.",
            display_name="UI designer",
            expose_errors=True,
        )
    )
    return True
