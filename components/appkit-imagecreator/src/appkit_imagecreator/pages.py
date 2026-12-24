"""Image Gallery page components for the new image creator UI.

This module provides the UI components for the image gallery:
- Scrollable image grid with delete buttons
- Floating prompt input with toolbar
- Style/size/quality/count popup menus
- Image zoom modal
- History drawer
"""

import reflex as rx

import appkit_mantine as mn
from appkit_imagecreator.components.controls import ghost_button, page_scroll_area
from appkit_imagecreator.components.history import history_drawer
from appkit_imagecreator.components.images import image_grid, image_zoom_modal
from appkit_imagecreator.components.prompt import prompt_input_bar
from appkit_imagecreator.state import ImageGalleryState
from appkit_ui.components.header import header


def _header_button(icon: str, label: str, on_click: rx.EventHandler) -> rx.Component:
    return ghost_button(
        rx.icon(icon, size=16),
        label,
        color_scheme="gray",
        on_click=on_click,
        cursor="pointer",
        padding="4px 8px",
        margin="-4px 12px -4px -8px",
        font_size="16px",
        line_height="24px",
    )


def gallery_header() -> rx.Component:
    """Header with title and action buttons."""
    return mn.group(
        _header_button(
            "paintbrush", "Raster leeren", ImageGalleryState.clear_grid_view
        ),
        _header_button("history", "Historie", ImageGalleryState.toggle_history),
        justify="flex-end",
        gap="12px",
        wrap="nowrap",
        width="100%",
    )


def image_generator_page() -> rx.Component:
    """Main image gallery page component."""
    return mn.box(
        header("Bildgenerator", header_items=gallery_header()),
        page_scroll_area(
            image_grid(),
            height="calc(100vh - 60px)",
        ),
        mn.box(
            prompt_input_bar(),
            position="fixed",
            bottom="24px",
            left="calc(50% + 9em)",
            transform="translateX(-50%)",
            width="100%",
            max_width="700px",
            padding="0 24px",
            z_index="100",
        ),
        image_zoom_modal(),
        history_drawer(),
        on_mount=[
            ImageGalleryState.init_generators,
            ImageGalleryState.initialize,
        ],
        width="100%",
        height="100vh",
        position="relative",
        background=rx.color("gray", 1),
    )
