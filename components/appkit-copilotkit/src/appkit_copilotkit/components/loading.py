"""What a page shows until its chat is drawn."""

from typing import Any, Final

import reflex as rx

import appkit_mantine as mn

_PLACEHOLDER: Final = "data-chat-placeholder"
# The chat's code is loaded on first use, and its thread may not be known yet.
_FRAME_STYLE: Final = {
    f"&:has([data-copilotkit]) [{_PLACEHOLDER}]": {"display": "none"},
}


def _message_lines() -> rx.Component:
    return mn.stack(
        mn.group(mn.skeleton(h="36px", w="45%", radius="lg"), justify="flex-end"),
        *(mn.skeleton(h="12px", w=width, radius="xl") for width in ("95%", "60%")),
        gap="sm",
        w="100%",
        maw="50rem",
        mx="auto",
        p="xl",
    )


def loading_frame(
    *children: Any, placeholder: rx.Component | None = None, **props: Any
) -> rx.Component:
    """A box that shows ``placeholder`` until a chat appears anywhere inside it."""
    style = _FRAME_STYLE | props.pop("style", {})
    return mn.box(
        mn.box(
            placeholder or _message_lines(),
            custom_attrs={_PLACEHOLDER: "true", "role": "status", "aria-busy": "true"},
        ),
        *children,
        style=style,
        **props,
    )
