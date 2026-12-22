"""Generative UI and A2UI examples: registration and the tab state."""

import json
from collections.abc import Callable

import pytest

from appkit_copilotkit import is_card, render_ui_card
from appkit_copilotkit.backend.runtime import AgentRegistry
from appkit_copilotkit.configuration import CopilotKitAgentConfig, CopilotKitConfig

from app.copilotkit_a2ui_demo import A2UI_AGENT_ID, register_a2ui_agent
from app.copilotkit_genui_demo import GENUI_AGENT_ID, MAP_EXAMPLE, register_genui_agent
from app.pages.examples.copilotkit_genui_examples import CopilotKitGenUiState

Register = Callable[[AgentRegistry, CopilotKitConfig], bool]


@pytest.mark.parametrize(
    ("register", "agent_id", "a2ui"),
    [
        (register_genui_agent, GENUI_AGENT_ID, False),
        (register_a2ui_agent, A2UI_AGENT_ID, True),
    ],
)
def test_register_unless_configured(
    register: Register, agent_id: str, a2ui: bool
) -> None:
    registry = AgentRegistry()
    assert register(registry, CopilotKitConfig())
    registration = registry.get(agent_id)
    assert registration is not None
    assert registration.a2ui is a2ui
    assert registration.prepare_run is not None

    configured = CopilotKitConfig(
        agents={agent_id: CopilotKitAgentConfig(model="test")}
    )
    assert not register(AgentRegistry(), configured)


def test_state_counts_complete_cards() -> None:
    state = CopilotKitGenUiState()
    handler = CopilotKitGenUiState.handle_card_rendered.fn  # type: ignore[attr-defined]
    handler(state, {"status": "executing"})
    handler(state, {"status": "complete", "tool_call_id": "t1"})
    assert state.cards == 1


def test_map_example_in_the_prompt_builds() -> None:
    assert is_card(render_ui_card(json.loads(MAP_EXAMPLE)))
