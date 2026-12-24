"""Page contents of the demo. The app adds the route, layout and login guard."""

from collections.abc import Sequence

import reflex as rx

import appkit_mantine as mn
from appkit_copilotkit_demo.catalog import DEMOS, ROUTE_PLANNER, Demo
from appkit_copilotkit_demo.shared.threads import DemoThreadState, preload_threads

STYLESHEET = rx.asset("copilotkit_demo.css", shared=True)
"""Goes into the app's ``stylesheets``."""


def _load(demos: Sequence[Demo]) -> list[rx.EventHandler]:
    resets = [demo.on_load for demo in demos if demo.on_load is not None]
    return [DemoThreadState.ensure_session_key, *resets]


def load_demos() -> list[rx.EventHandler]:
    """``on_load`` of the page that shows ``demos_page``."""
    return _load(DEMOS)


def load_route_planner() -> list[rx.EventHandler]:
    """``on_load`` of the page that shows ``route_planner_page``."""
    return _load([ROUTE_PLANNER])


def _header() -> rx.Component:
    return mn.group(
        mn.title("CopilotKit", order=2),
        mn.button(
            "New conversation",
            left_section=rx.icon("message-square-plus", size=16),
            variant="light",
            on_click=DemoThreadState.new_conversation,
        ),
        justify="space-between",
    )


def _tabs() -> rx.Component:
    # Panels unmount when hidden: only one copilot provider (and sidebar) is
    # mounted at a time, and the map gets its real size when shown.
    return mn.tabs(
        mn.tabs.list(
            *(
                mn.tabs.tab(
                    demo.label,
                    value=demo.key,
                    left_section=rx.icon(demo.icon, size=16),
                )
                for demo in DEMOS
            )
        ),
        *(mn.tabs.panel(demo.tab(), value=demo.key, pt="md") for demo in DEMOS),
        default_value=DEMOS[0].key,
        keep_mounted=False,
    )


def demos_page() -> rx.Component:
    """All demos, one tab each."""
    return mn.container(
        mn.stack(
            _header(),
            mn.text(
                "The server keeps each chat (cards included): switch tabs or "
                "reload the page and the conversation is still there.",
                c="dimmed",
                size="sm",
            ),
            preload_threads([demo.agent_id for demo in DEMOS]),
            _tabs(),
            gap="md",
        ),
        class_name="copilotkit-demo",
        size="xl",
        w="100%",
        py="md",
    )


def route_planner_page() -> rx.Component:
    """The route planner on a page of its own."""
    return mn.container(
        mn.stack(
            mn.title("CopilotKit Routes", order=2),
            ROUTE_PLANNER.tab(),
            gap="md",
        ),
        size="lg",
        w="100%",
        py="md",
    )
