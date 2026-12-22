"""The assistant."""

import reflex as rx

import appkit_mantine as mn
from appkit_assistant.backend.schemas import Suggestion
from appkit_assistant.roles import ASSISTANT_USER_ROLE
from appkit_copilotkit_assistant.ui import assistant_chat, load_assistant, thread_list
from appkit_ui.components.header import header
from appkit_user.authentication.components.components import (
    default_fallback,
    requires_role,
)

from app.components.navbar import app_navbar
from app.components.templates import authenticated

SUGGESTIONS = [
    Suggestion(prompt="Wie ist das Wetter in Gütersloh?", icon="cloud-sun"),
    Suggestion(prompt="Was ist die Hauptstadt von Frankreich?", icon="map-pin-house"),
    Suggestion(
        prompt="Was ist die Antwort auf das Leben, das Universum und den ganzen Rest?"
    ),
    Suggestion(prompt="Was ist der Sinn des Lebens?"),
]
HEIGHT = "calc(100vh - 76px)"


@authenticated(
    route="/assistant",
    title="Assistant",
    description="A demo page for the Assistant UI.",
    navbar=app_navbar(),
    on_load=load_assistant(),
)
def assistant_page() -> rx.Component:
    return requires_role(
        header("Assistent"),
        mn.group(
            mn.box(
                thread_list(),
                w="248px",
                h="100%",
                p="6px 12px",
                style={
                    "flexShrink": 0,
                    "backgroundColor": rx.color("gray", 1),
                    "borderRight": f"1px solid {rx.color('gray', 5)}",
                },
            ),
            assistant_chat(
                welcome_message="👋 Hallo, wie kann ich Dir heute helfen?",
                suggestions=SUGGESTIONS,
                flex="1",
                miw=0,
            ),
            h=HEIGHT,
            w="100%",
            gap=0,
            align="stretch",
            wrap="nowrap",
        ),
        role=ASSISTANT_USER_ROLE.name,
        fallback=default_fallback(),
    )
