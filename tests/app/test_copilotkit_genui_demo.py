"""Generative UI example: scripted specs, agent runs and the tab state."""

from typing import Any

import pytest
from pydantic_ai import AgentRunResultEvent
from pydantic_ai.messages import ToolReturnPart

from appkit_copilotkit import GENERATIVE_UI_TOOL, is_card, render_ui_card
from appkit_copilotkit.backend.runtime import AgentRegistry
from appkit_copilotkit.configuration import CopilotKitAgentConfig, CopilotKitConfig

from app.copilotkit_genui_demo import (
    GENUI_AGENT_ID,
    chart_spec,
    choices_spec,
    form_spec,
    genui_agent,
    map_spec,
    register_genui_agent,
    reply_to_submission,
    spec_for,
)
from app.pages.examples.copilotkit_genui_examples import CopilotKitGenUiState


@pytest.mark.parametrize("spec", [form_spec, chart_spec, map_spec, choices_spec])
def test_example_specs_build(spec: Any) -> None:
    assert is_card(render_ui_card(spec(), "x"))


@pytest.mark.parametrize(
    ("text", "summary"),
    [
        ("show me a booking form", "Room booking form"),
        ("umsatz als diagramm", "Revenue chart, first half-year"),
        ("sights in hamburg on a map", "Map of three sights in Hamburg"),
        ("hello", "Choice of example cards"),
    ],
)
def test_spec_for(text: str, summary: str) -> None:
    assert spec_for(text)[1] == summary


def test_form_has_named_inputs_and_actions() -> None:
    tree = render_ui_card(form_spec())["tree"]
    names: list[str] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            if node.get("$input"):
                names.append(node["props"]["name"])
            for child in node.get("children", []):
                walk(child)

    walk(tree)
    assert names == ["name", "date", "room", "people", "catering"]


def test_reply_to_submission() -> None:
    text = "Room booking:\n- Name: Jens\n- Date: 2026-12-10"
    assert reply_to_submission(text) == (
        "Thanks, I received your room booking with 2 values."
    )
    assert reply_to_submission("plain text") is None
    assert reply_to_submission("Note:\nnot a list") is None


async def _run(prompt: str) -> Any:
    """The scripted model only streams; return the final run result."""
    async with genui_agent().run_stream_events(prompt) as events:
        async for event in events:
            if isinstance(event, AgentRunResultEvent):
                return event.result
    raise AssertionError


async def test_request_gets_a_card() -> None:
    result = await _run("show me a revenue chart")
    returns = [
        p
        for m in result.all_messages()
        for p in m.parts
        if isinstance(p, ToolReturnPart)
    ]
    assert [p.tool_name for p in returns] == [GENERATIVE_UI_TOOL]
    assert is_card(returns[0].content)
    assert result.output.strip() == "Here you go."


async def test_submission_gets_text() -> None:
    result = await _run("Room booking:\n- Name: Jens")
    assert result.output.strip() == (
        "Thanks, I received your room booking with 1 values."
    )


def test_register_unless_configured() -> None:
    registry = AgentRegistry()
    assert register_genui_agent(registry, CopilotKitConfig())
    assert registry.get(GENUI_AGENT_ID) is not None

    configured = CopilotKitConfig(
        agents={GENUI_AGENT_ID: CopilotKitAgentConfig(model="test", generative_ui=True)}
    )
    assert not register_genui_agent(AgentRegistry(), configured)


def test_state_counts_complete_cards() -> None:
    state = CopilotKitGenUiState()
    handler = CopilotKitGenUiState.handle_card_rendered.fn  # type: ignore[attr-defined]
    handler(state, {"status": "executing"})
    handler(state, {"status": "complete", "tool_call_id": "t1"})
    assert state.cards == 1
