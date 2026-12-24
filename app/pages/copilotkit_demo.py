"""Pages of the CopilotKit demo."""

import reflex as rx

from appkit_copilotkit_demo.pages import (
    demos_page,
    load_demos,
    load_route_planner,
    route_planner_page,
)

from app.components.navbar import app_navbar
from app.components.templates import authenticated


@authenticated(
    route="/examples/copilotkit",
    title="CopilotKit",
    navbar=app_navbar(),
    with_header=False,
    on_load=load_demos(),
)
def copilotkit_demo_page() -> rx.Component:
    return demos_page()


@authenticated(
    route="/examples/copilotkit-route",
    title="CopilotKit Routes",
    navbar=app_navbar(),
    with_header=False,
    on_load=load_route_planner(),
)
def copilotkit_route_page() -> rx.Component:
    return route_planner_page()
