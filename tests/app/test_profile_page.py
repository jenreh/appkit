"""The profile page shows the page header like the other pages."""

from collections.abc import Callable
from typing import cast

import reflex as rx

from app.pages.profile import create_profile_page


def test_profile_page_shows_header_with_title() -> None:
    page = cast(
        Callable[[], rx.Component],
        create_profile_page(rx.fragment(), route="/profile-test", title="My title"),
    )

    assert "My title" in str(page())
