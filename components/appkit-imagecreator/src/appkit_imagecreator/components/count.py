import reflex as rx

import appkit_mantine as mn
from appkit_imagecreator.components.controls import (
    POPUP_ACCENT,
    ghost_button,
    outrank,
    popup,
)
from appkit_imagecreator.state import ImageGalleryState

# -----------------------------------------------------------------------------
# Count Popup Component
# -----------------------------------------------------------------------------


_TRACK_SHADOW = "inset 0 0 0 1px var(--gray-a5)"


def _count_option() -> rx.Component:
    return mn.stack(
        outrank(
            mn.slider(
                step=1,
                min=1,
                max=ImageGalleryState.count_options.length(),
                size="6px",
                thumb_size=13,
                label=rx.Var("null"),
                default_value=ImageGalleryState.selected_count,
                on_change=lambda value: ImageGalleryState.set_selected_count(
                    [value]
                ).throttle(100),
                style={
                    "width": "200px",
                    "height": "6px",
                    "padding": "0 5px",
                    "& .mantine-Slider-trackContainer": {
                        "height": "6px",
                        "cursor": "default",
                    },
                    "& .mantine-Slider-track::before": {
                        "insetInline": "-5px",
                        "background": "var(--gray-a3)",
                        "boxShadow": _TRACK_SHADOW,
                    },
                    "& .mantine-Slider-bar": {
                        "insetInlineStart": "-5px",
                        "width": "calc(var(--slider-bar-width) - 9px)",
                        "background": f"var(--{POPUP_ACCENT}-9)",
                        "boxShadow": _TRACK_SHADOW,
                    },
                    "& .mantine-Slider-thumb": {
                        "border": "none",
                        "background": "white",
                        "boxShadow": "0 0 0 1px var(--black-a4)",
                        "cursor": "default",
                    },
                },
            )
        ),
        mn.text(
            f"Anzahl der Bilder: {ImageGalleryState.selected_count}",
            size="12px",
            lh="16px",
            lts="0.0025em",
        ),
        gap="16px",
        padding="9px",
        width="100%",
    )


def count_popup() -> rx.Component:
    """Popup for selecting number of images to generate."""
    return popup(
        ghost_button(
            ImageGalleryState.count_label,
            font_weight="500",
            cursor="pointer",
            margin="-4px 3px",
            on_click=ImageGalleryState.toggle_count_popup,
        ),
        _count_option(),
        label="Wähle die Anzahl der zu generierenden Bilder",
        opened=ImageGalleryState.count_popup_open,
        on_toggle=ImageGalleryState.toggle_count_popup,
    )
