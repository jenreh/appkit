"""CopilotKit generative UI example: the agent designs mn.* cards on the fly."""

import logging
from typing import Any

import reflex as rx

import appkit_mantine as mn
from appkit_copilotkit import CardRenderSpec
from appkit_copilotkit import copilotkit as ck
from appkit_copilotkit.ui_tools import GENERATIVE_UI_TOOL

from app.copilotkit_genui_demo import GENUI_AGENT_ID
from app.pages.examples.copilotkit_threads import (
    CopilotKitThreadState,
    has_thread,
    sidebar_frame,
    thread_id,
)

logger = logging.getLogger(__name__)

GENUI_CARDS = [CardRenderSpec(name=GENERATIVE_UI_TOOL, title="Card")]
SUGGESTIONS = [
    {"title": "Booking form", "message": "Build a form to book a table for dinner"},
    {
        "title": "Revenue chart",
        "message": "Chart the monthly revenue of a small bakery",
    },
    {"title": "Map", "message": "Show the best sights of Lisbon on a map"},
    {"title": "Surprise me", "message": "What can you build?"},
]


class CopilotKitGenUiState(rx.State):
    """Counts the cards the agent has drawn in the chat."""

    cards: int = 0

    @rx.event
    def handle_card_rendered(self, call: dict[str, Any]) -> None:
        if call.get("status") == "complete":
            self.cards += 1
            logger.debug("render_ui: card %s drawn", call.get("tool_call_id"))


def _copilot() -> rx.Component:
    return ck(
        ck.chat_suggestions(suggestions=SUGGESTIONS, agent_id=GENUI_AGENT_ID),
        ck.run_events(
            agent_id=GENUI_AGENT_ID, on_run_error=CopilotKitThreadState.show_run_error
        ),
        ck.card_renderers(
            GENUI_CARDS,
            agent_id=GENUI_AGENT_ID,
            on_tool_call_rendered=CopilotKitGenUiState.handle_card_rendered,
        ),
        ck.default_tool_renderer(),
        rx.cond(
            has_thread(),
            ck.sidebar(
                agent_id=GENUI_AGENT_ID,
                thread_id=thread_id(GENUI_AGENT_ID),
                is_modal_default_open=True,
                labels={"modalHeaderTitle": "UI designer"},
            ),
        ),
        agent_id=GENUI_AGENT_ID,
    )


def _feature(icon: str, title: str, text: str) -> rx.Component:
    return mn.paper(
        mn.group(
            mn.theme_icon(rx.icon(icon, size=18), variant="light", size="lg"),
            mn.text(title, fw=600),
            gap="sm",
        ),
        mn.text(text, size="sm", c="dimmed", mt="xs"),
        with_border=True,
        p="md",
        radius="md",
    )


def genui_tab() -> rx.Component:
    """Explanation and chat of the generative UI tab."""
    return mn.stack(
        mn.text(
            "The agent answers with cards it writes as JSON specs of mn.* "
            "components; the server builds them with the real components and "
            "the chat draws them. Ask for any form, chart, table or map.",
            c="dimmed",
        ),
        mn.simple_grid(
            _feature(
                "layout-template",
                "Any mn.* component",
                "Layout, text, badges, tables, charts, dates, maps and icons "
                "from the UI catalog.",
            ),
            _feature(
                "text-cursor-input",
                "Forms that answer",
                "Named inputs are collected; a submit button sends them to "
                "the agent as your next message.",
            ),
            _feature(
                "history",
                "Kept in the history",
                "Cards are data in the tool result: they come back after a "
                "reload, and answered forms stay locked.",
            ),
            cols={"base": 1, "md": 3},
        ),
        mn.text(
            "Cards drawn on this page: ",
            CopilotKitGenUiState.cards,
            size="sm",
            c="dimmed",
        ),
        sidebar_frame(_copilot()),
        gap="md",
    )
