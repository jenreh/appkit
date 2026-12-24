"""Generative UI demo: the tab state and the example in the prompt."""

import json

from appkit_copilotkit import is_card, render_ui_card
from appkit_copilotkit_demo.generative_ui.agent import MAP_EXAMPLE
from appkit_copilotkit_demo.generative_ui.state import GenerativeUiPageState


def test_state_counts_complete_cards() -> None:
    state = GenerativeUiPageState()
    handler = GenerativeUiPageState.handle_card_rendered.fn  # type: ignore[attr-defined]
    handler(state, {"status": "executing"})
    handler(state, {"status": "complete", "tool_call_id": "t1"})
    assert state.cards == 1


def test_map_example_in_the_prompt_builds() -> None:
    assert is_card(render_ui_card(json.loads(MAP_EXAMPLE)))
