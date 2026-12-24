import reflex as rx

import appkit_mantine as mn
from appkit_imagecreator.components.controls import (
    POPUP_ACCENT,
    ghost_button,
    popup_menu,
)
from appkit_imagecreator.state import SIZE_OPTIONS, ImageGalleryState

# -----------------------------------------------------------------------------
# Image Size Menu
# -----------------------------------------------------------------------------


# As a var, because a component in ``custom_attrs`` loses its import.
_CHECK_ICON = rx.Var.create(
    rx.icon("check", size=16, color=rx.color(POPUP_ACCENT, 9)),
)


def _size_option(option: dict) -> rx.Component:
    """Render a size option item."""
    return mn.menu.radio_item(
        # Mantine's radio item has no left section.
        mn.group(
            rx.icon(option["icon"], size=17),
            option["label"],
            gap="8px",
            wrap="nowrap",
        ),
        value=option["label"],
        close_menu_on_click=True,
        custom_attrs={"checkIcon": _CHECK_ICON},
    )


def _active_size_icon() -> rx.Component:
    """Get the icon for the currently selected size."""
    match_cases = [
        (opt["label"], rx.icon(opt["icon"], size=17)) for opt in SIZE_OPTIONS
    ]
    return rx.match(
        ImageGalleryState.selected_size,
        *match_cases,
        rx.icon("ratio", size=17),
    )


def image_props_popup() -> rx.Component:
    """Menu for selecting the image size."""
    return popup_menu(
        ghost_button(_active_size_icon(), cursor="pointer"),
        mn.menu.radio_group(
            *[_size_option(opt) for opt in SIZE_OPTIONS],
            value=ImageGalleryState.selected_size,
            on_change=ImageGalleryState.set_selected_size,
        ),
        label="Wähle die Größe des Bildes",
    )
