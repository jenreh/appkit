"""Layouts of the app: pages with a navbar, and pages without a session."""

from typing import Final

import reflex as rx

import appkit_mantine as mn
from appkit_demo.components.navbar import app_navbar

THEME: Final = mn.create_theme(
    primary_color="warm_blue",
    primary_shade={"light": 5, "dark": 6},
    font_family="Roboto Flex",
    headings={"fontFamily": "Roboto Flex", "fontWeight": "600"},
    colors={
        "warm_blue": [
            "#f2f3f5",
            "#e2e4e9",
            "#c3c7d2",
            "#9ea5b8",
            "#76809a",
            "#545e7e",
            "#3d4663",
            "#2c3350",
            "#1c2238",
            "#0e1220",
        ],
    },
)


def app_layout(content: rx.Component, *, with_header: bool = False) -> rx.Component:
    """Navbar on the left and the content beside it, in the theme of the app."""
    return mn.mantine_provider(
        mn.flex(
            app_navbar(),
            mn.stack(
                content,
                w="100%",
                m="48px 0 0 0" if with_header else "0",
                p="0" if with_header else "24px",
                flex="1",
                min_w="0",
                h="100vh",
                style={"overflowY": "auto", "overflowX": "hidden"},
            ),
            w="100%",
            h="100vh",
            align="flex-start",
            pos="relative",
            p="0",
            style={"overflow": "hidden"},
        ),
        theme=THEME,
    )


def splash_layout(content: rx.Component) -> rx.Component:
    """Layout of the login and the other pages without a session."""
    return rx.theme(
        rx.center(content, width="100%", height="100vh", class_name="splash-container"),
        has_background=True,
        appearance="dark",
    )
