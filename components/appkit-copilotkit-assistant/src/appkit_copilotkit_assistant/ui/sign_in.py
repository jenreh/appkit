"""The card that asks for the sign-in to an MCP server."""

import reflex as rx

import appkit_mantine as mn
from appkit_copilotkit_assistant.state.sign_in import McpSignInState


def sign_in_listener() -> rx.Component:
    """Goes on when the callback window reports the sign-in.

    Must stand in the page itself: inside a component's prop, ``on_mount`` runs
    only once, when that component mounts.
    """
    return rx.cond(
        McpSignInState.finished != "",
        rx.el.span(on_mount=McpSignInState.resume, display="none"),
    )


def sign_in_card() -> rx.Component:
    """Shown above the composer while a run waits for a sign-in."""
    return rx.cond(
        McpSignInState.url != "",
        mn.alert(
            mn.stack(
                mn.text(
                    McpSignInState.server_name,
                    " benötigt Ihre Anmeldung, um fortzufahren.",
                    size="sm",
                ),
                mn.group(
                    mn.button("Anmelden", size="xs", on_click=McpSignInState.start),
                    mn.button(
                        "Abbrechen",
                        size="xs",
                        variant="default",
                        on_click=McpSignInState.close,
                    ),
                    gap="xs",
                ),
                gap="sm",
            ),
            title="Anmeldung erforderlich",
            icon=rx.icon("lock-keyhole", size=18),
            color="yellow",
            m="sm",
            radius="md",
        ),
    )
