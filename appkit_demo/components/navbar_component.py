from typing import Any

import reflex as rx

import appkit_mantine as mn
from appkit_apps import PROFILE_ROUTE
from appkit_apps.navigation import app_switcher
from appkit_assistant.ui import forget_assistant
from appkit_auth.public_path import public_path
from appkit_demo.plugin import plugin
from appkit_mantine.states import LoadingState
from appkit_ui.components.header import SIDEBAR_WIDTH
from appkit_user.authentication.components.components import requires_admin
from appkit_user.authentication.states import LoginState

accent_bg_color = rx.color("accent", 3)
gray_bg_color = rx.color("gray", 3)

text_color = rx.color("gray", 11)
accent_text_color = rx.color("accent", 9)

border = f"1px solid {rx.color('gray', 5)}"
border_radius = "var(--radius-2)"

box_shadow_right_light = "inset -5px -5px 15px -5px rgba(0, 0, 0, 0.1)"
box_shadow_right_dark = "inset -5px -5px 15px -5px rgba(0.9, 0.9, 0.9, 0.1)"

sidebar_width = SIDEBAR_WIDTH


def admin_sidebar_item(
    label: str, icon: str, url: str, svg: str | None = None
) -> rx.Component:
    active = (rx.State.router.page.path == url.lower()) | (
        (rx.State.router.page.path == "/") & label == "Overview"
    )

    return rx.link(
        mn.box(
            mn.group(
                rx.cond(
                    svg,
                    rx.image(svg, height="16px", width="16px", fill="var(--gray-9)"),
                    rx.icon(
                        icon,
                        size=15,
                        color=rx.cond(
                            active,
                            accent_text_color,
                            text_color,
                        ),
                    ),
                ),
                mn.text(
                    label,
                    size="sm",
                ),
                style={
                    "background_color": rx.cond(
                        active,
                        accent_bg_color,
                        "transparent",
                    ),
                    "_hover": {
                        "background_color": rx.cond(
                            active,
                            accent_bg_color,
                            gray_bg_color,
                        ),
                        "color": rx.cond(
                            active,
                            accent_text_color,
                            text_color,
                        ),
                        "opacity": "1",
                    },
                    "opacity": rx.cond(
                        active,
                        "1",
                        "0.95",
                    ),
                    "border_radius": border_radius,
                },
                align="center",
                width="100%",
                p="3px 9px",
            ),
            padding="3px 9px",
            ml="15px",
        ),
        on_click=[
            LoadingState.set_is_loading(True),
        ],
        underline="none",
        href=url,
        width="100%",
        margin="0",
        color=rx.cond(
            active,
            accent_text_color,
            text_color,
        ),
    )


def sidebar_item(label: str, url: str, icon: str | None = None) -> rx.Component:
    active = (rx.State.router.page.path == url.lower()) | (
        (rx.State.router.page.path == "/") & label == "Overview"
    )

    icon_component = (
        rx.spacer() if not icon else rx.icon(icon, size=17, margin_right="6px")
    )

    return rx.link(
        mn.group(
            icon_component,
            mn.text(
                label,
                size="md",
                fw="regular",
                style={
                    "color": rx.cond(
                        active,
                        accent_text_color,
                        text_color,
                    ),
                },
            ),
            style={
                "background_color": rx.cond(
                    active,
                    accent_bg_color,
                    "transparent",
                ),
                "_hover": {
                    "background_color": rx.cond(
                        active,
                        accent_bg_color,
                        gray_bg_color,
                    ),
                    "color": rx.cond(
                        active,
                        accent_text_color,
                        text_color,
                    ),
                    "opacity": "1",
                },
                "opacity": rx.cond(
                    active,
                    "1",
                    "0.95",
                ),
                "border_radius": border_radius,
            },
            align="center",
            w="100%",
            gap="3px",
            p="0.35em",
        ),
        on_click=[
            LoadingState.set_is_loading(True),
        ],
        underline="none",
        href=url,
        width="100%",
    )


def sidebar_sub_item(
    label: str,
    url: str,
    icon: str | None = None,  # noqa: ARG001
    svg: str | None = None,  # noqa: ARG001
) -> rx.Component:
    active = (rx.State.router.page.path == url.lower()) | (
        (rx.State.router.page.path == "/") & label == "Overview"
    )

    return rx.link(
        rx.box(
            mn.group(
                mn.text(
                    label,
                    size="sm",
                    fw="regular",
                ),
                style={
                    "color": rx.cond(
                        active,
                        accent_text_color,
                        text_color,
                    ),
                    "background_color": rx.cond(
                        active,
                        accent_bg_color,
                        "transparent",
                    ),
                    "_hover": {
                        "background_color": rx.cond(
                            active,
                            accent_bg_color,
                            gray_bg_color,
                        ),
                        "color": rx.cond(
                            active,
                            accent_text_color,
                            text_color,
                        ),
                        "opacity": "1",
                    },
                    "opacity": rx.cond(
                        active,
                        "1",
                        "0.95",
                    ),
                },
                align="center",
                border_radius=border_radius,
                width="90%",
                p="3px 9px",
                ml="6px",
            ),
            border_left=f"1px solid {rx.color('gray', 7)}",
            padding="3px",
        ),
        on_click=[
            LoadingState.set_is_loading(True),
        ],
        underline="none",
        href=url,
        width="100%",
        padding="0",
        margin="0 0 0 13px",
    )


def sidebar_icon_button(
    label: str,
    icon: str,
    url: str,
) -> rx.Component:
    active = (rx.State.router.page.path == url.lower()) | (
        (rx.State.router.page.path == "/") & label == "Overview"
    )

    return rx.link(
        rx.tooltip(
            mn.group(
                rx.icon(icon, size=17),
                style={
                    "color": rx.cond(
                        active,
                        accent_text_color,
                        text_color,
                    ),
                    "background_color": rx.cond(
                        active,
                        accent_bg_color,
                        "transparent",
                    ),
                    "_hover": {
                        "background_color": rx.cond(
                            active,
                            accent_bg_color,
                            gray_bg_color,
                        ),
                        "color": rx.cond(
                            active,
                            accent_text_color,
                            text_color,
                        ),
                        "opacity": "1",
                    },
                    "opacity": rx.cond(
                        active,
                        "1",
                        "0.95",
                    ),
                    "border_radius": border_radius,
                },
                p="0.35em",
                br=border_radius,
            ),
            content=label,
        ),
        on_click=[
            LoadingState.set_is_loading(True),
        ],
        underline="none",
        href=url,
    )


def logout_button() -> rx.Component:
    return rx.link(
        rx.tooltip(
            mn.group(
                rx.icon("log-out", size=18),
                style={
                    "color": text_color,
                    "_hover": {
                        "background_color": gray_bg_color,
                        "color": text_color,
                        "opacity": "1",
                    },
                    "opacity": "0.95",
                    "border_radius": border_radius,
                },
                p="0.35em",
            ),
            content="Abmelden",
        ),
        underline="none",
        on_click=[
            *forget_assistant(),
            LoginState.terminate_session,
            LoginState.logout,
        ],
    )


def navbar_default_header() -> rx.Component:
    return mn.group(
        rx.color_mode_cond(
            rx.image(public_path("/img/logo.svg"), height="56px", margin_top="1.25em"),
            rx.image(
                public_path("/img/logo_dark.svg"), height="56px", margin_top="1.25em"
            ),
        ),
        rx.spacer(),
        align="center",
        width="100%",
        p="0.35em",
        mb="1em",
    )


def navbar_default_footer(version: str) -> rx.Component:
    return mn.stack(
        mn.group(
            sidebar_icon_button(label="Profil", icon="user", url=PROFILE_ROUTE),
            app_switcher(),
            rx.color_mode.button(style={"opacity": "0.8", "scale": "0.95"}),
            rx.spacer(),
            logout_button(),
            wrap="nowrap",
            justify="center",
            align="center",
            w="100%",
        ),
        mn.text(
            f"Version {version}",
            size="xs",
            w="100%",
            ml="3px",
            c="gray",
        ),
        justify="start",
        align="start",
        width="100%",
        p="0.35em",
    )


def navbar(
    navbar_items: rx.Component,
    version: str,
    navbar_admin_items: rx.Component,
    navbar_header: rx.Component | None = None,
    navbar_footer: rx.Component | None = None,
    **kwargs: Any,
) -> rx.Component:
    if navbar_header is None:
        navbar_header = navbar_default_header()

    if navbar_footer is None:
        navbar_footer = navbar_default_footer(version=version)

    # Outer box reserves space in document flow for fixed sidebar
    return rx.box(
        mn.stack(
            rx.box(
                class_name=rx.cond(
                    LoadingState.is_loading, "rainbow-gradient-bar", "default-bar"
                ),
            ),
            navbar_header,
            mn.stack(
                sidebar_item(
                    label="Assistent",
                    icon="bot-message-square",
                    url=plugin.context.route("/assistant"),
                ),
                sidebar_item(
                    label="Bildgenerator",
                    icon="image",
                    url=plugin.context.route("/image-gallery"),
                ),
                sidebar_item(
                    label="CopilotKit",
                    icon="sparkles",
                    url=plugin.context.route("/examples/copilotkit"),
                ),
                align="start",
                w="100%",
                gap="2px",
            ),
            mn.scroll_area.stateful(
                navbar_items,
                w="100%",
                type="hover",
                scrollbars="y",
                scrollbar_size="6px",
                show_controls=False,
                persist_key=plugin.context.storage_key("navbar_scroll_area"),
                flex="1",
                min_height="0",
                height="100%",
            ),
            mn.stack(
                requires_admin(
                    navbar_admin_items,
                ),
                align="start",
                w="100%",
                gap="0",
            ),
            navbar_footer,
            justify="end",
            align="end",
            w=sidebar_width,
            h="100dvh",
            p="1em",
            gap="6px",
            position="fixed",
            top="0",
            left="0",
            z_index="1000",
            style={
                "background": rx.color("gray", 2),
                "border_right": border,
                "box_shadow": rx.color_mode_cond(
                    light=box_shadow_right_light,
                    dark=box_shadow_right_dark,
                ),
            },
        ),
        min_width=sidebar_width,
        width=sidebar_width,
        height="100vh",
        **kwargs,
    )
