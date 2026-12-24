import reflex as rx

import appkit_mantine as mn
from appkit_imagecreator.components.controls import (
    POPUP_ACCENT,
    popup,
    themed_image,
    tooltip,
)
from appkit_imagecreator.state import ImageGalleryState

# -----------------------------------------------------------------------------
# Style Popup Component
# -----------------------------------------------------------------------------


def _style_item(style_data: tuple[str, dict]) -> rx.Component:
    """Render a single style option in the popup."""
    style_name = style_data[0]
    style_info = style_data[1]

    selected = ImageGalleryState.selected_style == style_name

    return tooltip(
        mn.box(
            themed_image(
                src=style_info["path"],
                border_radius="8px",
                cursor="pointer",
                border=rx.cond(
                    selected,
                    f"3px solid {rx.color(POPUP_ACCENT, 9)}",
                    "3px solid transparent",
                ),
                transition="all 0.2s ease",
                style={
                    "width": "80px",
                    "height": "80px",
                    "opacity": rx.cond(selected, "1", "0.8"),
                    "_hover": {"opacity": "1", "transform": "scale(1.05)"},
                },
            ),
            on_click=ImageGalleryState.set_selected_style(style_name),
        ),
        label=style_name,
    )


def style_popup() -> rx.Component:
    """Popup for selecting image style with dynamic image trigger."""
    return popup(
        mn.box(
            rx.cond(
                ImageGalleryState.selected_style != "",
                themed_image(
                    src=ImageGalleryState.selected_style_path,
                    width="24px",
                    height="24px",
                    cursor="pointer",
                    border_radius="4px",
                    margin_top="3px",
                    margin_left="3px",
                    flex="none",
                    custom_attrs={"alt": ImageGalleryState.selected_style},
                ),
                mn.center(
                    rx.icon("palette", size=17, color=rx.color("accent", 11)),
                    cursor="pointer",
                    width="100%",
                    height="100%",
                    border_radius="8px",
                    _hover={"background": rx.color("accent", 3)},
                ),
            ),
            on_click=ImageGalleryState.toggle_style_popup,
            display="flex",
            width="32px",
            height="32px",
            margin_right="3px",
        ),
        mn.flex(
            rx.foreach(ImageGalleryState.styles_preset, _style_item),
            wrap="wrap",
            max_width="240px",
            margin="4px",
        ),
        label="Wähle den Stil deines Bildes",
        opened=ImageGalleryState.style_popup_open,
        on_toggle=ImageGalleryState.toggle_style_popup,
        position="top-start",
    )
