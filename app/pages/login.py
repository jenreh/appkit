"""Sign-in page using the same layout as the homepage."""

import reflex as rx

import appkit_mantine as mn
from appkit_auth.public_path import public_path
from appkit_user.authentication.components import login_form
from appkit_user.authentication.states import LoginState

from app.components.navbar import app_navbar
from app.components.templates import navbar_layout


@navbar_layout(
    route="/login",
    title="Anmelden",
    navbar=mn.box(app_navbar(), visible_from="sm"),
    on_load=LoginState.clear_session_storage_token,
)
def login() -> rx.Component:
    return mn.container(
        mn.stack(
            mn.group(
                mn.title("Anmelden", order=1, size="xl"),
                rx.link("Zur Startseite", href="/", size="2"),
                justify="space-between",
            ),
            mn.box(
                login_form(
                    logo=public_path("/img/appkit_logo.svg"),
                    logo_dark=public_path("/img/appkit_logo_dark.svg"),
                ),
                class_name="login-form",
            ),
            gap="lg",
            maw="25rem",
        ),
        size="lg",
        w="100%",
    )
