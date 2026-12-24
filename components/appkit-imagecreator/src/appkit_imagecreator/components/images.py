from __future__ import annotations

import reflex as rx

import appkit_mantine as mn
from appkit_imagecreator.backend.models import GeneratedImageModel
from appkit_imagecreator.components.controls import (
    EASING,
    POPUP_ACCENT,
    POPUP_BACKGROUND,
    POPUP_FONT,
    POPUP_ITEM_RADIUS,
    ghost_button,
    solid_icon_button,
    themed_image,
)
from appkit_imagecreator.state import ImageGalleryState

# -----------------------------------------------------------------------------
# Image Grid Component
# -----------------------------------------------------------------------------


def _image_card(image: GeneratedImageModel) -> rx.Component:
    """Render a single image card in the grid."""
    upload_badge = rx.cond(
        image.is_uploaded,
        solid_icon_button(
            "upload",
            icon_size=14,
            color_scheme="blue",
            position="absolute",
            top="8px",
            right="8px",
            z_index="10",
            width="32px",
            height="32px",
            border_radius="var(--radius-2)",
            cursor="default",
        ),
    )

    # Action buttons container - shown on hover
    action_buttons = rx.fragment(
        # X button - remove from view (top left)
        solid_icon_button(
            "x",
            on_click=lambda: ImageGalleryState.fade_out_and_remove_image(image.id),
            position="absolute",
            top="8px",
            left="8px",
            z_index="10",
        ),
        mn.group(
            solid_icon_button(
                "download",
                on_click=lambda: ImageGalleryState.download_image(image.id),
            ),
            solid_icon_button(
                "plus",
                on_click=lambda: ImageGalleryState.add_image_to_prompt(image.id),
            ),
            solid_icon_button(
                "pencil",
                on_click=lambda: ImageGalleryState.copy_config_to_prompt(image.id),
            ),
            solid_icon_button(
                "zoom-in",
                on_click=lambda: ImageGalleryState.open_zoom_modal(image.id),
            ),
            gap="4px",
            position="absolute",
            bottom="8px",
            right="8px",
            z_index="10",
        ),
    )

    hover_overlay = mn.box(
        action_buttons,
        upload_badge,
        position="absolute",
        inset="0",
        background="transparent",
        style={"opacity": "0"},
        transition="opacity 0.2s ease-in-out",
        border_radius="8px",
        class_name="hover-overlay",
    )

    return mn.box(
        themed_image(
            src=image.image_url,
            key=f"img-{image.id}",
            width="100%",
            height="100%",
            custom_attrs={"loading": "lazy"},
            border_radius="8px",
            cursor="pointer",
        ),
        hover_overlay,
        key=f"card-{image.id}",
        position="relative",
        width="100%",
        aspect_ratio="1",
        overflow="hidden",
        border_radius="8px",
        border=rx.cond(
            image.is_uploaded,
            f"1px solid {rx.color('blue', 8)}",
            f"1px solid {rx.color('gray', 4)}",
        ),
        _hover={
            "& .hover-overlay": {"opacity": "1"},
        },
        class_name=rx.cond(
            ImageGalleryState.fading_image_ids.contains(image.id),
            "image-card-fade-out",
            "image-card-slide-in",
        ),
    )


def _uploading_card() -> rx.Component:
    """Render a loading card while images are being uploaded."""
    return mn.box(
        mn.box(
            # Content overlay
            mn.stack(
                rx.spinner(size="3"),
                mn.text(
                    "Uploading images...",
                    size="14px",
                    lh="20px",
                    c="var(--gray-11)",
                    ta="center",
                ),
                gap="12px",
                position="absolute",
                top="50%",
                left="50%",
                transform="translate(-50%, -50%)",
                width="100%",
                padding="16px",
                align="center",
                justify="center",
            ),
            position="relative",
            width="100%",
            aspect_ratio="1",
            overflow="hidden",
            border_radius="8px",
            border=f"1px solid {rx.color('blue', 6)}",
            background=rx.color("blue", 2),
        ),
        width="100%",
    )


def _generating_card() -> rx.Component:
    """Render a loading card while image is being generated."""
    # CSS for animated gradient background
    css_code = """
@property --bg-start {
  syntax: '<color>';
  initial-value: rgba(255,255,255,0.95);
  inherits: false;
}

@property --bg-mid {
  syntax: '<color>';
  initial-value: rgba(245,245,245,0.9);
  inherits: false;
}

@property --bg-end {
  syntax: '<color>';
  initial-value: rgba(230,230,230,0.85);
  inherits: false;
}

/* 2. Apply the gradient once using the variables */
.generating-bg {
  /* Note: 400% size zooms in significantly; ensure this matches your design intent */
  background-size: 400% 400%;
  background-image: radial-gradient(
    circle at center,
    var(--bg-start) 0%,
    var(--bg-mid) 50%,
    var(--bg-end) 100%
  );
  animation: bgCycle 10s linear infinite;
}

/* 3. Animate only the variable values */
@keyframes bgCycle {
  0% {
    --bg-start: rgba(255,255,255,0.95);
    --bg-mid:   rgba(245,245,245,0.9);
    --bg-end:   rgba(230,230,230,0.85);
  }
  33% {
    --bg-start: rgba(255,240,230,0.95);
    --bg-mid:   rgba(255,220,200,0.9);
    --bg-end:   rgba(255,200,170,0.85);
  }
  66% {
    --bg-start: rgba(230,245,255,0.95);
    --bg-mid:   rgba(200,230,255,0.9);
    --bg-end:   rgba(170,215,255,0.85);
  }
  100% {
    --bg-start: rgba(255,255,255,0.95);
    --bg-mid:   rgba(245,245,245,0.9);
    --bg-end:   rgba(230,230,230,0.85);
  }
}
"""

    return mn.box(
        mn.box(
            # Gradient background with blur effect
            rx.el.style(css_code),
            mn.box(
                # This box renders the animated gradient via the class above.
                class_name="generating-bg",
                position="absolute",
                inset="0",
                border_radius="8px",
            ),
            # Content overlay
            mn.stack(
                mn.text(
                    ImageGalleryState.generating_prompt,
                    size="14px",
                    lh="20px",
                    c="var(--gray-11)",
                    ta="center",
                    maw="80%",
                    line_clamp=4,
                ),
                position="absolute",
                top="50%",
                left="50%",
                transform="translate(-50%, -50%)",
                width="100%",
                padding="16px",
                align="center",
                justify="center",
            ),
            # Cancel button (x)
            solid_icon_button(
                "x",
                position="absolute",
                top="8px",
                left="8px",
                on_click=ImageGalleryState.cancel_generation,
            ),
            # Edit button at bottom
            mn.box(
                rx.icon("pencil", size=14, color=rx.color("gray", 9)),
                position="absolute",
                bottom="8px",
                right="8px",
                cursor="not-allowed",
                opacity="0.5",
            ),
            position="relative",
            width="100%",
            aspect_ratio="1",
            overflow="hidden",
            border_radius="8px",
            border=f"1px solid {rx.color('gray', 4)}",
        ),
        width="100%",
    )


def image_grid() -> rx.Component:
    """Scrollable grid of generated images."""
    fade_in_css = """
@keyframes fadeIn {
  from { opacity: 0; }
  to { opacity: 1; }
}
.image-card-slide-in {
  animation: fadeIn 0.4s ease-in both;
}
@keyframes fadeOut {
  from { opacity: 1; }
  to { opacity: 0; }
}
.image-card-fade-out {
  animation: fadeOut 0.35s ease-out forwards;
}
"""
    return rx.cond(
        ImageGalleryState.loading_images,
        mn.center(
            rx.spinner(size="3"),
            width="100%",
            padding="64px",
        ),
        rx.cond(
            ImageGalleryState.has_images
            | ImageGalleryState.is_generating
            | ImageGalleryState.is_uploading,
            mn.box(
                rx.el.style(fade_in_css),
                mn.box(
                    # Show uploading card first when uploading
                    rx.cond(
                        ImageGalleryState.is_uploading,
                        _uploading_card(),
                    ),
                    # Show generating card when generating
                    rx.cond(
                        ImageGalleryState.is_generating,
                        _generating_card(),
                    ),
                    # Then show existing images
                    rx.foreach(ImageGalleryState.images, _image_card),
                    style={
                        "display": "grid",
                        "grid-template-columns": (
                            "repeat(auto-fill, minmax(300px, 1fr))"
                        ),
                        "gap": "16px",
                    },
                ),
                width="100%",
                padding="24px",
                padding_bottom="200px",  # Space for floating input
            ),
            mn.center(
                mn.stack(
                    rx.icon("image", size=48, color=rx.color("gray", 8)),
                    mn.text(
                        "No images yet",
                        size="16px",
                        lh="24px",
                        c="var(--gray-9)",
                    ),
                    mn.text(
                        "Start by entering a prompt below",
                        size="14px",
                        lh="20px",
                        c="var(--gray-8)",
                    ),
                    gap="8px",
                    align="center",
                ),
                width="100%",
                min_height="400px",
            ),
        ),
    )


# -----------------------------------------------------------------------------
# Image Zoom Modal Component
# -----------------------------------------------------------------------------


_ZOOM_TRANSITION = {
    "duration": 200,
    "exitDuration": 100,
    "timingFunction": EASING,
    "transition": {
        "in": {"opacity": 1, "transform": "translateY(0) scale(1)"},
        "out": {"opacity": 0, "transform": "translateY(5px) scale(0.97)"},
        "transitionProperty": "transform, opacity",
    },
}


_ZOOM_SHADOW = (
    "var(--shadow-6, 0 0 0 1px color-mix(in oklab, var(--gray-a3), var(--gray-3) 25%), "
    "0 12px 60px var(--black-a3), 0 16px 64px var(--gray-a2), "
    "0 16px 36px -20px var(--gray-a7))"
)


def _zoom_detail(label: str, value: str | rx.Var[str]) -> rx.Component:
    """Render one labeled value in the details of the zoomed image."""
    return mn.group(
        mn.text(label, size="14px", lh="20px", c="var(--gray-9)"),
        mn.text(value, size="14px", lh="20px"),
        gap="8px",
    )


def _zoom_prompt() -> rx.Component:
    """Render the prompt and, if there is one, the enhanced prompt."""
    image = ImageGalleryState.zoom_image
    return mn.scroll_area(
        mn.text(image.prompt, size="16px", lh="1.6", fw="500"),
        rx.cond(
            image.enhanced_prompt,
            mn.box(
                mn.text(
                    "Optimierter Prompt:",
                    size="14px",
                    lh="20px",
                    fw="500",
                    c="var(--gray-9)",
                ),
                mn.text(
                    image.enhanced_prompt,
                    size="14px",
                    lh="1.5",
                    c="var(--gray-11)",
                ),
                margin_top="8px",
            ),
        ),
        min_height="80px",
        max_height="528px",
    )


def _zoom_navigation_button(
    icon: str, label: str, enabled: rx.Var[bool], on_click: rx.EventHandler
) -> rx.Component:
    return mn.action_icon(
        rx.icon(icon, size=20),
        variant="subtle",
        size="lg",
        disabled=~enabled,
        opacity=rx.cond(enabled, "1", "0.25"),
        aria_label=label,
        on_click=on_click,
    )


def _zoom_details() -> rx.Component:
    """Render the side panel with close button, details and navigation."""
    image = ImageGalleryState.zoom_image
    border = f"1px solid {rx.color('gray', 5)}"
    return mn.flex(
        mn.flex(
            ghost_button(
                rx.icon("x", size=24),
                color_scheme=POPUP_ACCENT,
                padding="6px",
                margin="-6px",
                border_radius=POPUP_ITEM_RADIUS,
                cursor="pointer",
                on_click=ImageGalleryState.close_zoom_modal,
            ),
            justify="flex-end",
            width="100%",
            padding="16px 16px 0",
            flex_shrink="0",
        ),
        rx.cond(
            image.is_not_none(),
            mn.stack(
                _zoom_prompt(),
                mn.divider(color="var(--gray-a6)", width="100%"),
                _zoom_detail("Modell:", image.model),
                _zoom_detail(
                    "Qualität:", rx.cond(image.quality, image.quality, "auto")
                ),
                _zoom_detail("Größe:", f"{image.width}x{image.height}"),
                gap="12px",
                align="flex-start",
                width="100%",
                padding="8px 24px 24px",
                flex="1",
            ),
        ),
        mn.group(
            _zoom_navigation_button(
                "chevron-left",
                "Previous image",
                ImageGalleryState.can_navigate_previous,
                ImageGalleryState.navigate_to_previous_image,
            ),
            _zoom_navigation_button(
                "chevron-right",
                "Next image",
                ImageGalleryState.can_navigate_next,
                ImageGalleryState.navigate_to_next_image,
            ),
            gap="6px",
            padding="12px 16px 16px",
            border_top=border,
            flex_shrink="0",
        ),
        direction="column",
        flex="1",
        min_width="300px",
        border_left=border,
        background=rx.color("gray", 2),
        overflow="hidden",
    )


def image_zoom_modal() -> rx.Component:
    """Modal for viewing image in full size with details."""
    return mn.modal(
        mn.flex(
            mn.center(
                rx.cond(
                    ImageGalleryState.zoom_image.is_not_none(),
                    themed_image(
                        src=ImageGalleryState.zoom_image.image_url,
                        fit="contain",
                        max_width="100%",
                        max_height="80vh",
                        width="auto",
                        flex="none",
                        border_radius="8px",
                    ),
                ),
                flex="2",
                padding="24px",
            ),
            _zoom_details(),
            width="100%",
            height="100%",
        ),
        opened=ImageGalleryState.zoom_modal_open,
        on_close=ImageGalleryState.close_zoom_modal,
        centered=True,
        with_close_button=False,
        padding=0,
        overlay_props={
            "color": "var(--color-overlay, var(--black-a6))",
            "backgroundOpacity": 1,
        },
        transition_props=_ZOOM_TRANSITION,
        # Apps restyle ``.mantine-Modal-*`` for their form dialogs. An own name keeps
        # the borderless image view out of those rules.
        special_props=[rx.Var('{"__staticSelector": "ImageZoom"}')],
        custom_attrs={
            "styles": {
                "inner": {
                    "padding": "32px 16px max(32px, 6vh)",
                },
                "content": {
                    "flex": "0 1 auto",
                    "width": "1200px",
                    "maxWidth": "90vw",
                    "maxHeight": "90vh",
                    "overflow": "hidden",
                    "borderRadius": "18px",
                    "background": POPUP_BACKGROUND,
                    "boxShadow": _ZOOM_SHADOW,
                    "color": "var(--gray-12)",
                    "fontFamily": POPUP_FONT,
                },
            },
        },
    )
