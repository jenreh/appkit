"""Page state of the generative UI demo."""

import logging
from typing import Any

import reflex as rx

logger = logging.getLogger(__name__)


class GenerativeUiPageState(rx.State):
    """Counts the cards the agent has drawn in the chat."""

    cards: int = 0

    @rx.event
    def handle_card_rendered(self, call: dict[str, Any]) -> None:
        if call.get("status") == "complete":
            self.cards += 1
            logger.debug("render_ui: card %s drawn", call.get("tool_call_id"))
