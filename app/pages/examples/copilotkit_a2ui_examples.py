"""CopilotKit A2UI example: surfaces that build up while the agent writes them."""

import reflex as rx

import appkit_mantine as mn
from appkit_copilotkit import copilotkit as ck

from app.copilotkit_a2ui_demo import A2UI_AGENT_ID
from app.pages.examples.copilotkit_threads import has_thread, thread_id

SUGGESTIONS = [
    {"title": "Sales dashboard", "message": "Show me the sales dashboard"},
    {"title": "Berlin map", "message": "Show me a map of Berlin"},
    {"title": "Signup form", "message": "Show me a signup form"},
    {"title": "Compare headphones", "message": "Compare three headphones"},
    {"title": "Basic catalog", "message": "Show me a basic catalog example"},
]


def _copilot() -> rx.Component:
    return ck(
        ck.chat_suggestions(suggestions=SUGGESTIONS, agent_id=A2UI_AGENT_ID),
        ck.default_tool_renderer(),
        rx.cond(
            has_thread(),
            rx.box(
                ck.chat(
                    agent_id=A2UI_AGENT_ID,
                    thread_id=thread_id(A2UI_AGENT_ID),
                    labels={"modalHeaderTitle": "A2UI designer"},
                ),
                height="78vh",
                width="100%",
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
            "surface. Without a configured LLM a scripted model writes the specs.",
            c="dimmed",
        ),
        _copilot(),
        gap="md",
    )
