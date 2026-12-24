"""Mantine controls in the look of the page's Radix theme.

Inside the page, colors and radii are the CSS variables of the Radix theme. Popups
render in a portal on ``<body>``, outside the theme element, where only the colors
of ``:root`` exist. The ``POPUP_*`` constants stand in for the rest.
"""

from typing import Any

import reflex as rx
from reflex.style import Style

import appkit_mantine as mn

POPUP_ACCENT = "blue"
POPUP_RADIUS = "12px"
POPUP_ITEM_RADIUS = "6px"
# ``<body>`` has these variables in dark mode only, the fallbacks are the light values.
POPUP_BACKGROUND = "var(--color-panel-solid, white)"
POPUP_SHADOW = (
    "var(--shadow-5, 0 0 0 1px color-mix(in oklab, var(--gray-a3), var(--gray-3) 25%), "
    "0 12px 60px var(--black-a3), 0 12px 32px -16px var(--gray-a5))"
)
# Radix draws popups in its own default font, not in the font of the app.
POPUP_FONT = (
    "-apple-system, BlinkMacSystemFont, 'Segoe UI (Custom)', Roboto, "
    "'Helvetica Neue', 'Open Sans (Custom)', system-ui, sans-serif, "
    "'Apple Color Emoji', 'Segoe UI Emoji'"
)

EASING = "cubic-bezier(0.16, 1, 0.3, 1)"

_POPUP_TRANSITION = {
    "duration": 160,
    "exitDuration": 100,
    "timingFunction": EASING,
    "transition": {
        "in": {"opacity": 1, "transform": "translateY(0) scale(1)"},
        "out": {"opacity": 0, "transform": "translateY(4px) scale(0.97)"},
        "common": {"transformOrigin": "bottom"},
        "transitionProperty": "transform, opacity",
    },
}

_POPUP_SURFACE = {
    "border": "none",
    "border_radius": POPUP_RADIUS,
    "background": POPUP_BACKGROUND,
    "box_shadow": POPUP_SHADOW,
    "font_family": POPUP_FONT,
}

_BUTTON_STYLE = {
    "display": "inline-flex",
    "align_items": "center",
    "justify_content": "center",
    "text_align": "center",
    "flex_shrink": "0",
    "user_select": "none",
    "vertical_align": "top",
}


def outrank(component: rx.Component) -> rx.Component:
    """Let the component's styles win over Mantine's own, whichever loads last."""
    component.style = Style({"&&": component.style})
    return component


def _button(*children: Any, color: str, **props: Any) -> rx.Component:
    # ``color`` as a prop would become an HTML attribute.
    return outrank(mn.unstyled_button(*children, style={"color": color}, **props))


def _focus_ring(offset: str) -> dict[str, str]:
    return {"outline": "2px solid var(--focus-8)", "outline_offset": offset}


def ghost_button(
    *children: Any, color_scheme: str = "accent", **props: Any
) -> rx.Component:
    """Button without a background until it is hovered."""
    defaults = {
        **_BUTTON_STYLE,
        "gap": "4px",
        "padding": "8px",
        "margin": "-4px -8px",
        "border_radius": "var(--radius-2)",
        "color": f"var(--{color_scheme}-a11)",
        "font_size": "14px",
        "line_height": "20px",
        "_hover": {"background": f"var(--{color_scheme}-a3)"},
        "_active": {"background": f"var(--{color_scheme}-a4)"},
        "_focus_visible": _focus_ring("-1px"),
    }
    return _button(*children, **{**defaults, **props})


def solid_button(
    *children: Any, color_scheme: str = "accent", **props: Any
) -> rx.Component:
    """Button filled with the given Radix color."""
    defaults = {
        **_BUTTON_STYLE,
        "height": "32px",
        "padding": "0 12px",
        "border_radius": "var(--radius-2)",
        "background": f"var(--{color_scheme}-9)",
        "color": f"var(--{color_scheme}-contrast)",
        "_hover": {"background": f"var(--{color_scheme}-10)"},
        "_active": {
            "background": f"var(--{color_scheme}-10)",
            "filter": "var(--base-button-solid-active-filter)",
        },
        "_focus_visible": _focus_ring("2px"),
    }
    return _button(*children, **{**defaults, **props})


def solid_icon_button(
    icon: str, icon_size: int = 12, color_scheme: str = "gray", **props: Any
) -> rx.Component:
    """Small square button that holds one icon."""
    defaults = {
        "width": "24px",
        "height": "24px",
        "padding": "0",
        "border_radius": "var(--radius-1)",
        "cursor": "pointer",
    }
    return solid_button(
        rx.icon(icon, size=icon_size),
        color_scheme=color_scheme,
        **{**defaults, **props},
    )


def themed_image(**props: Any) -> rx.Component:
    """Image whose size and radius hold against Mantine's defaults."""
    return outrank(mn.image(**props))


def tooltip(target: rx.Component, label: str | rx.Var[str]) -> rx.Component:
    """Tooltip above the target."""
    return mn.tooltip(
        target,
        label=label,
        position="top",
        offset=6,
        open_delay=200,
        with_arrow=True,
        arrow_size=7,
        multiline=True,
        transition_props={**_POPUP_TRANSITION, "duration": 140},
        custom_attrs={
            "styles": {
                "tooltip": {
                    "width": "max-content",
                    "maxWidth": "360px",
                    "padding": "4px 8px",
                    "borderRadius": POPUP_ITEM_RADIUS,
                    "background": "var(--gray-12)",
                    "color": "var(--gray-1)",
                    "fontFamily": POPUP_FONT,
                    "fontSize": "12px",
                    "lineHeight": "16px",
                    "letterSpacing": "0.0025em",
                },
            },
        },
    )


def popup(
    trigger: rx.Component,
    *children: Any,
    label: str,
    opened: rx.Var[bool],
    on_toggle: rx.EventHandler,
    position: str = "top",
) -> rx.Component:
    """Popover above a trigger that also carries a tooltip.

    The trigger has to call ``on_toggle`` on click, because Mantine leaves that
    to the caller of a controlled popover.
    """
    return mn.popover(
        tooltip(mn.popover.target(trigger), label),
        outrank(
            mn.popover.dropdown(
                *children,
                padding="16px",
                **_POPUP_SURFACE,
                style={"color": "var(--gray-12)"},
            )
        ),
        opened=opened,
        on_change=lambda _: on_toggle(),
        position=position,
        offset=8,
        trap_focus=True,
        transition_props=_POPUP_TRANSITION,
    )


def popup_menu(trigger: rx.Component, *items: Any, label: str) -> rx.Component:
    """Menu above a trigger that also carries a tooltip."""
    return mn.menu(
        tooltip(mn.menu.target(trigger), label),
        outrank(mn.menu.dropdown(*items, padding="8px", **_POPUP_SURFACE)),
        position="top",
        offset=8,
        transition_props=_POPUP_TRANSITION,
    )


def page_scroll_area(*children: Any, height: str) -> rx.Component:
    """Scroll area with a thin scrollbar that shows on hover."""
    return mn.scroll_area(
        *children,
        type="hover",
        scrollbar_size="4px",
        scroll_hide_delay=600,
        offset_scrollbars=False,
        height=height,
        width="100%",
        styles={
            "scrollbar": {
                "padding": 0,
                "background": "var(--gray-a3)",
                "borderRadius": "var(--radius-1)",
            },
            "thumb": {
                "background": "var(--gray-a8)",
                "borderRadius": "inherit",
            },
        },
    )
