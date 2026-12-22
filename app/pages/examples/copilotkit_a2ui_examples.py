"""CopilotKit A2UI example: surfaces that build up while the agent writes them."""

import reflex as rx

import appkit_mantine as mn
from appkit_copilotkit import copilotkit as ck

from app.copilotkit_a2ui_demo import A2UI_AGENT_ID
from app.pages.examples.copilotkit_threads import (
    CopilotKitThreadState,
    has_thread,
    thread_id,
)

SUGGESTIONS = [
    {"title": "Sales dashboard", "message": "Draw a sales dashboard for a bike shop"},
    {"title": "Berlin map", "message": "Plan one day in Berlin on a map"},
    {"title": "Signup form", "message": "Build a signup form for a yoga class"},
    {"title": "Compare headphones", "message": "Compare three types of headphones"},
    {
        "title": "Basic catalog",
        "message": "Draw a small greeting card with the basic catalog",
    },
]


def _copilot() -> rx.Component:
    return ck(
        ck.chat_suggestions(suggestions=SUGGESTIONS, agent_id=A2UI_AGENT_ID),
        ck.run_events(
            agent_id=A2UI_AGENT_ID, on_run_error=CopilotKitThreadState.show_run_error
        ),
        ck.default_tool_renderer(),
        rx.cond(
            has_thread(),
            mn.box(
                ck.chat(
                    agent_id=A2UI_AGENT_ID,
                    thread_id=thread_id(A2UI_AGENT_ID),
                    labels={"modalHeaderTitle": "A2UI designer"},
                ),
                h="78vh",
                w="100%",
            ),
        ),
        agent_id=A2UI_AGENT_ID,
        a2ui=True,
    )


def a2ui_tab() -> rx.Component:
    """Explanation and chat of the A2UI tab."""
    return mn.stack(
        mn.text(
            "The agent writes a surface in A2UI Express; the chat draws it while "
            "the tool arguments still stream. Charts, tables and the map are "
            "bound to a data model, so a click or a form submit updates the same "
            "surface. Ask for any dashboard, map, form or comparison.",
            c="dimmed",
        ),
        ck.loading_frame(_copilot()),
        gap="md",
    )
