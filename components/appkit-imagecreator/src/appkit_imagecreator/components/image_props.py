import reflex as rx

import appkit_mantine as mn
from appkit_imagecreator.components.controls import (
    POPUP_ACCENT,
    ghost_button,
    popup,
)
from appkit_imagecreator.state import SIZE_OPTIONS, ImageGalleryState

# -----------------------------------------------------------------------------
# Config Popup Component (Size & Quality)
# -----------------------------------------------------------------------------


def _size_option(option: dict) -> rx.Component:
    """Render a size option item."""
    return mn.box(
        mn.group(
            rx.cond(
                ImageGalleryState.selected_size == option["label"],
                rx.icon("check", size=16, color=rx.color(POPUP_ACCENT, 9)),
                mn.box(width="16px"),
            ),
            rx.icon(option["icon"], size=17),
            mn.text(option["label"], size="14px", lh="20px", width="100%"),
            gap="8px",
            wrap="nowrap",
            width="100%",
        ),
        padding="8px 12px",
        cursor="pointer",
        border_radius="4px",
        _hover={"background": rx.color("gray", 3)},
        on_click=ImageGalleryState.set_selected_size(option["label"]),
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
    """Popup for selecting size and quality."""
    return popup(
        ghost_button(
            _active_size_icon(),
            cursor="pointer",
            on_click=ImageGalleryState.toggle_config_popup,
        ),
        mn.stack(
            *[_size_option(opt) for opt in SIZE_OPTIONS],
            gap="4px",
            align="flex-start",
            min_width="200px",
        ),
        label="Wähle die Größe des Bildes",
        opened=ImageGalleryState.config_popup_open,
        on_toggle=ImageGalleryState.toggle_config_popup,
    )
