"""The demos of the page, in tab order. A new demo is one more entry here."""

from collections.abc import Callable
from dataclasses import dataclass

import reflex as rx

from appkit_copilotkit.backend.runtime import AgentRegistration
from appkit_copilotkit_demo.a2ui.agent import A2UI_AGENT_ID, a2ui_registration
from appkit_copilotkit_demo.a2ui.ui import a2ui_tab
from appkit_copilotkit_demo.generative_ui.agent import (
    GENERATIVE_UI_AGENT_ID,
    generative_ui_registration,
)
from appkit_copilotkit_demo.generative_ui.ui import generative_ui_tab
from appkit_copilotkit_demo.route_planner.agent import (
    ROUTE_AGENT_ID,
    route_registration,
)
from appkit_copilotkit_demo.route_planner.state import RoutePageState
from appkit_copilotkit_demo.route_planner.ui import route_tab
from appkit_copilotkit_demo.sales_dashboard.agent import (
    DASHBOARD_AGENT_ID,
    dashboard_registration,
)
from appkit_copilotkit_demo.sales_dashboard.state import DashboardPageState
from appkit_copilotkit_demo.sales_dashboard.ui import dashboard_tab
from appkit_copilotkit_demo.todos.agent import TODO_AGENT_ID, todo_registration
from appkit_copilotkit_demo.todos.state import TodoPageState
from appkit_copilotkit_demo.todos.ui import todo_tab


@dataclass(frozen=True, kw_only=True)
class Demo:
    """One agent and the tab that shows it."""

    key: str
    label: str
    icon: str
    agent_id: str
    registration: Callable[[], AgentRegistration]
    tab: Callable[[], rx.Component]
    on_load: rx.EventHandler | None = None
    configurable: bool = False
    """An agent with the same id in the app's configuration replaces this one."""


TODOS = Demo(
    key="todos",
    label="Todos & tools",
    icon="list-checks",
    agent_id=TODO_AGENT_ID,
    registration=todo_registration,
    tab=todo_tab,
    on_load=TodoPageState.reset_run_status,
)
ROUTE_PLANNER = Demo(
    key="route",
    label="Route planner",
    icon="map",
    agent_id=ROUTE_AGENT_ID,
    registration=route_registration,
    tab=route_tab,
    on_load=RoutePageState.reset_run_status,
)
SALES_DASHBOARD = Demo(
    key="dashboard",
    label="Sales dashboard",
    icon="chart-column",
    agent_id=DASHBOARD_AGENT_ID,
    registration=dashboard_registration,
    tab=dashboard_tab,
    on_load=DashboardPageState.reset_run_status,
)
GENERATIVE_UI = Demo(
    key="genui",
    label="Generative UI",
    icon="sparkles",
    agent_id=GENERATIVE_UI_AGENT_ID,
    registration=generative_ui_registration,
    tab=generative_ui_tab,
    configurable=True,
)
A2UI = Demo(
    key="a2ui",
    label="A2UI",
    icon="layout-dashboard",
    agent_id=A2UI_AGENT_ID,
    registration=a2ui_registration,
    tab=a2ui_tab,
    configurable=True,
)

DEMOS: tuple[Demo, ...] = (TODOS, ROUTE_PLANNER, SALES_DASHBOARD, GENERATIVE_UI, A2UI)
