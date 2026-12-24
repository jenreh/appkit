# -----------------------------------------------------------------------------
# History Drawer Component
# -----------------------------------------------------------------------------
import reflex as rx

import appkit_mantine as mn
from appkit_imagecreator.backend.models import GeneratedImageModel
from appkit_imagecreator.components.controls import solid_icon_button, themed_image
from appkit_imagecreator.state import ImageGalleryState


def _history_image_card(image: GeneratedImageModel) -> rx.Component:
    """Render a single image card in the history drawer.

    Shows only X button on hover (no pencil/edit button).
    Clicking the image adds it to the main grid.
    """
    delete_button = solid_icon_button(
        "trash",
        color_scheme="red",
        border_radius="6px",
        position="absolute",
        top="4px",
        right="4px",
        z_index="10",
        on_click=lambda: ImageGalleryState.delete_image_from_db(image.id),
    )

    hover_overlay = rx.cond(
        ImageGalleryState.deleting_image_id != image.id,
        mn.box(
            delete_button,
            position="absolute",
            inset="0",
            background="rgba(0,0,0,0.3)",
            style={"opacity": "0"},
            transition="opacity 0.2s ease-in-out",
            border_radius="6px",
            class_name="history-hover-overlay",
        ),
        rx.fragment(),
    )

    deleting_overlay = rx.cond(
        ImageGalleryState.deleting_image_id == image.id,
        mn.box(
            mn.center(
                rx.spinner(size="3", color="white"),
                width="100%",
                height="100%",
            ),
            position="absolute",
            inset="0",
            background="rgba(0,0,0,0.6)",
            border_radius="6px",
            z_index="20",
            pointer_events="none",
        ),
        rx.fragment(),
    )

    return mn.box(
        mn.box(
            themed_image(
                src=image.image_url,
                width="120px",
                height="120px",
                max_width="100%",
                custom_attrs={"loading": "lazy"},
                border_radius="6px",
                cursor="pointer",
            ),
            hover_overlay,
            deleting_overlay,
            position="relative",
            width="100%",
            aspect_ratio="1",
            overflow="hidden",
            border_radius="6px",
            border=rx.cond(
                image.is_uploaded,
                f"1px solid {rx.color('blue', 8)}",
                f"1px solid {rx.color('gray', 4)}",
            ),
            _hover={
                "& .history-hover-overlay": {"opacity": "1"},
            },
            on_click=lambda: ImageGalleryState.add_history_image_to_grid(image.id),
        ),
        width="100%",
    )


def _history_date_group(
    date_label: str, images: list[GeneratedImageModel]
) -> rx.Component:
    """Render a group of images for a specific date."""
    return mn.stack(
        mn.title(
            date_label,
            order=1,
            size="16px",
            fw="700",
            lh="1.55",
            c="var(--gray-12)",
            padding_left="12px",
            padding_top="8px",
            padding_bottom="8px",
        ),
        mn.box(
            rx.foreach(
                images,
                _history_image_card,
            ),
            display="grid",
            grid_template_columns="repeat(3, 1fr)",
            gap="8px",
            padding_left="12px",
            padding_right="12px",
            padding_bottom="16px",
        ),
        width="100%",
        gap="0",
        align="flex-start",
    )


def history_drawer() -> rx.Component:
    """History drawer that slides in from the right.

    Shows all images of the user grouped by date with delete capability.
    Clicking an image adds it to the main grid.
    """
    drawer_content = mn.stack(
        rx.cond(
            ImageGalleryState.history_images.length() > 0,
            mn.scroll_area(
                rx.foreach(
                    ImageGalleryState.history_images_by_date,
                    lambda group: _history_date_group(group[0], group[1]),
                ),
                width="100%",
                height="calc(100vh - 102px)",
            ),
            mn.center(
                mn.stack(
                    rx.icon("image-off", size=32, color=rx.color("gray", 8)),
                    mn.text(
                        "Noch keine Bilder in der Historie",
                        size="16px",
                        lh="1.55",
                        c="var(--gray-9)",
                    ),
                    gap="0",
                    align="center",
                ),
                flex="1",
                width="100%",
            ),
        ),
        width="100%",
        gap="12px",
        align="flex-start",
    )

    return mn.drawer(
        drawer_content,
        title="Historie",
        position="right",
        offset="9px",
        radius="md",
        overlay_props={"backgroundOpacity": 0.5, "blur": 4},
        with_close_button=True,
        close_on_click_outside=True,
        opened=ImageGalleryState.history_drawer_open,
        on_close=ImageGalleryState.close_history_drawer,
    )
