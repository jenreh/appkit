from typing import Any

import reflex as rx

import appkit_mantine as mn
from appkit_imagecreator.backend.models import GeneratedImageModel
from appkit_imagecreator.components.controls import (
    POPUP_ACCENT,
    POPUP_BACKGROUND,
    POPUP_FONT,
    POPUP_ITEM_RADIUS,
    POPUP_RADIUS,
    POPUP_SHADOW,
    ghost_button,
    solid_button,
    solid_icon_button,
    themed_image,
    tooltip,
)
from appkit_imagecreator.components.count import count_popup
from appkit_imagecreator.components.image_props import image_props_popup
from appkit_imagecreator.components.keyboard_handler import keyboard_shortcuts
from appkit_imagecreator.components.styles import style_popup
from appkit_imagecreator.state import ImageGalleryState

# -----------------------------------------------------------------------------
# Prompt Input Component
# -----------------------------------------------------------------------------


_CHEVRON_PATH = (
    "M0.135232 3.15803C0.324102 2.95657 0.640521 2.94637 0.841971 3.13523L4.5 "
    "6.56464L8.158 3.13523C8.3595 2.94637 8.6759 2.95657 8.8648 3.15803C9.0536 "
    "3.35949 9.0434 3.67591 8.842 3.86477L4.84197 7.6148C4.64964 7.7951 4.35036 "
    "7.7951 4.15803 7.6148L0.158031 3.86477C-0.0434285 3.67591 -0.0536285 3.35949 "
    "0.135232 3.15803Z"
)
_CHECK_PATH = (
    "M8.53547 0.62293C8.88226 0.849446 8.97976 1.3142 8.75325 1.66099L4.5083 "
    "8.1599C4.38833 8.34356 4.19397 8.4655 3.9764 8.49358C3.75883 8.52167 3.53987 "
    "8.45309 3.3772 8.30591L0.616113 5.80777C0.308959 5.52987 0.285246 5.05559 "
    "0.563148 4.74844C0.84105 4.44128 1.31533 4.41757 1.62249 4.69547L3.73256 "
    "6.60459L7.49741 0.840706C7.72393 0.493916 8.18868 0.396414 8.53547 0.62293Z"
)

# The dropdown builds its options itself, so they can only be styled by class. The
# selected option is highlighted until the pointer or the keyboard picks another.
_MODEL_DROPDOWN_CSS = f"""
.model-dropdown.model-dropdown {{
  padding: 8px;
  border: none;
  border-radius: {POPUP_RADIUS};
  background: {POPUP_BACKGROUND};
  box-shadow: {POPUP_SHADOW};
  color: var(--gray-12);
  font-family: {POPUP_FONT};
}}
.model-dropdown.model-dropdown .mantine-ScrollArea-viewport {{
  padding: 0;
}}
.model-option.model-option {{
  position: relative;
  display: flex;
  align-items: center;
  height: 32px;
  padding: 0 24px;
  border-radius: {POPUP_ITEM_RADIUS};
  background: transparent;
  font-size: 14px;
  line-height: 20px;
  white-space: nowrap;
  cursor: default;
}}
.model-option.model-option:is(:hover, [data-combobox-selected]),
.model-dropdown:not(:has(.model-option:is(:hover, [data-combobox-selected])))
  .model-option[data-checked] {{
  background: var(--{POPUP_ACCENT}-9);
  color: var(--{POPUP_ACCENT}-contrast);
}}
.model-option[data-checked]::before {{
  content: "";
  position: absolute;
  left: 7px;
  width: 10px;
  height: 10px;
  background: currentcolor;
  clip-path: path("{_CHECK_PATH}");
}}
"""

_SWITCH_STYLE = {
    "& .mantine-Switch-track": {
        "width": "28px",
        "minWidth": "28px",
        "height": "16px",
        "cursor": "default",
        "backgroundColor": "var(--gray-a3)",
        "backgroundImage": (
            "linear-gradient(to right, var(--accent-track) 40%, transparent 60%)"
        ),
        "backgroundSize": "72px 100%",
        "backgroundRepeat": "no-repeat",
        "backgroundPosition": "100%",
        "boxShadow": "inset 0 0 0 1px var(--gray-a5)",
        "transition": "background-position 160ms linear",
    },
    "& input:checked + .mantine-Switch-track": {"backgroundPosition": "0%"},
    "& .mantine-Switch-thumb": {
        "width": "14px",
        "height": "14px",
        "insetInlineStart": "1px",
        "background": "white",
        "boxShadow": (
            "0 0 1px 1px var(--black-a2), 0 1px 1px var(--black-a1), "
            "0 2px 4px -1px var(--black-a1)"
        ),
        "transition": "inset-inline-start 140ms cubic-bezier(0.45, 0.05, 0.55, 0.95)",
    },
    "& input:checked + * > .mantine-Switch-thumb": {
        "insetInlineStart": "13px",
        "boxShadow": (
            "0 1px 3px var(--black-a2), 0 2px 4px -1px var(--black-a1), "
            "0 0 0 1px var(--black-a1), 0 0 0 1px var(--accent-a4), "
            "-1px 0 1px var(--black-a2)"
        ),
    },
}


def _selected_image_thumbnail(image: GeneratedImageModel) -> rx.Component:
    """Render a small thumbnail for selected images in the prompt area."""
    return mn.box(
        themed_image(
            src=image.image_url,
            width="48px",
            height="48px",
            border_radius="6px",
        ),
        solid_icon_button(
            "x",
            icon_size=10,
            width="16px",
            height="16px",
            position="absolute",
            top="-6px",
            right="-6px",
            border_radius="12px",
            on_click=lambda: ImageGalleryState.remove_image_from_prompt(image.id),
        ),
        position="relative",
    )


def _submit() -> rx.Component:
    return rx.cond(
        ~ImageGalleryState.is_generating,
        solid_button(
            rx.icon("arrow-right", size=18, opacity="0.9"),
            id="prompt-submit",
            type="submit",
            on_click=ImageGalleryState.generate_images,
        ),
        solid_button(
            rx.icon("x", size=18, opacity="0.9"),
            color_scheme="tomato",
            id="prompt-cancel",
            type="submit",
            on_click=ImageGalleryState.cancel_generation,
        ),
    )


def _glyph(path: str, **props: Any) -> rx.Component:
    """Render a Radix glyph, which Lucide has no equal for."""
    return rx.el.svg(
        rx.el.path(d=path),
        width="9",
        height="9",
        view_box="0 0 9 9",
        fill="currentcolor",
        **props,
    )


def _model_selector() -> rx.Component:
    """Dropdown for selecting the image generation model."""
    return rx.cond(
        ImageGalleryState.generators.length() > 0,
        rx.fragment(
            rx.el.style(_MODEL_DROPDOWN_CSS),
            mn.combobox_popover(
                mn.combobox_popover.target(
                    ghost_button(
                        mn.text(
                            ImageGalleryState.current_generator_label,
                            span=True,
                            truncate=True,
                            size="16px",
                            lh="24px",
                        ),
                        _glyph(_CHEVRON_PATH, flex_shrink="0"),
                        justify_content="space-between",
                        gap="6px",
                        padding="4px 8px",
                        margin="-4px -8px -4px 3px",
                        max_width="292px",
                        color="var(--accent-12)",
                        text_align="start",
                        **{
                            "&[aria-expanded='true']": {
                                "background": "var(--accent-a3)"
                            }
                        },
                    ),
                ),
                data=ImageGalleryState.generators.map(
                    lambda gen: {"value": gen["id"], "label": gen["label"]}
                ),
                value=ImageGalleryState.generator,
                on_change=ImageGalleryState.set_generator,
                allow_deselect=False,
                with_check_icon=False,
                combobox_props={
                    "position": "top-start",
                    "offset": 4,
                    "width": "max-content",
                    "classNames": {
                        "dropdown": "model-dropdown",
                        "option": "model-option",
                    },
                },
            ),
        ),
    )


def _enhance_prompt_checkbox() -> rx.Component:
    return tooltip(
        mn.group(
            rx.icon(
                "sparkles",
                size=14,
                color=rx.cond(
                    ImageGalleryState.enhance_prompt,
                    rx.color("blue", 10),
                    rx.color("gray", 9),
                ),
            ),
            mn.switch(
                checked=ImageGalleryState.enhance_prompt,
                on_change=ImageGalleryState.set_enhance_prompt,
                style=_SWITCH_STYLE,
                custom_attrs={"withThumbIndicator": False},
            ),
            gap="4px",
            wrap="nowrap",
            cursor="pointer",
            padding="8px 10px",
            border_radius="4px",
            _hover={"background": rx.color("accent", 3)},
        ),
        label="Prompt automatisch verbessern (KI optimiert den Prompt)",
    )


def _reference_image_upload() -> rx.Component:
    """Upload reference images from local files."""
    return rx.upload.root(
        tooltip(
            ghost_button(
                rx.icon("paperclip", size=17),
                cursor="pointer",
                margin="-4px 3px -4px -6px",
            ),
            label="Lade bis zu 5 Referenzbilder hoch (JPG, PNG, WebP, max 20MB je Bild)",  # noqa: E501
        ),
        id="image_upload",
        accept={
            "image/jpeg": [".jpg", ".jpeg"],
            "image/png": [".png"],
            "image/webp": [".webp"],
        },
        multiple=True,
        max_files=5,
        on_drop=ImageGalleryState.handle_upload(
            rx.upload_files(upload_id="image_upload")
        ),
    )


def _clear() -> rx.Component:
    return tooltip(
        ghost_button(
            rx.icon("paintbrush", size=17),
            margin="-4px 12px -4px -8px",
            on_click=ImageGalleryState.clear_prompt(),
            type="reset",
        ),
        label="Prompt löschen",
    )


def prompt_input_bar() -> rx.Component:
    """Floating prompt input bar with toolbar icons."""
    return mn.box(
        keyboard_shortcuts(),
        mn.box(
            rx.form(
                # Selected images row
                rx.cond(
                    ImageGalleryState.selected_images.length() > 0,
                    mn.group(
                        rx.foreach(
                            ImageGalleryState.selected_images,
                            _selected_image_thumbnail,
                        ),
                        gap="8px",
                        padding_bottom="8px",
                    ),
                ),
                mn.textarea(
                    id="image-prompt-area",
                    placeholder="Beschreibe das Bild, das du erstellen möchtest...",
                    default_value=ImageGalleryState.prompt,
                    on_blur=ImageGalleryState.set_prompt,
                    width="100%",
                    autosize=True,
                    min_rows=2,
                    max_rows=5,
                    variant="unstyled",
                ),
                mn.group(
                    style_popup(),
                    image_props_popup(),
                    count_popup(),
                    _reference_image_upload(),
                    _enhance_prompt_checkbox(),
                    _model_selector(),
                    mn.box(flex="1"),
                    _clear(),
                    _submit(),
                    width="100%",
                    gap="4px",
                    wrap="nowrap",
                ),
            ),
            width="100%",
        ),
        background=rx.color("gray", 1),
        border=f"1px solid {rx.color('gray', 9)}",
        border_radius="9px",
        padding="9px",
        box_shadow="0 2px 12px rgba(0, 0, 0, .2)",
        width="100%",
        max_width="700px",
    )
