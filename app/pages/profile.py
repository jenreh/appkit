from typing import Any

import reflex as rx

import appkit_mantine as mn
from appkit_ui.components.header import header
from appkit_user.user_management.components.user_profile import user_profile_view

from app.components.templates import authenticated


def create_profile_page(
    navbar: rx.Component,
    route: str = "/profile",
    title: str = "Profil",
    **kwargs: Any,
) -> rx.Component:
    """Create the profile page with authentication.

    Args:
        navbar: The navigation bar to use in the page.

    Returns:
        The profile page component.
    """

    @authenticated(
        route=route,
        title=title,
        navbar=navbar,
    )
    def _profile_page() -> rx.Component:
        """The profile page.

        Returns:
            The UI for the profile page.
        """
        return mn.stack(
            header(title),
            user_profile_view(**kwargs),
            pb="4rem",
        )

    return _profile_page
