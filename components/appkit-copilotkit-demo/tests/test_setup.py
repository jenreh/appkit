"""Registration of the demo agents and the page that lists the demos."""

import pytest

from appkit_copilotkit.backend.runtime import AgentRegistry
from appkit_copilotkit.configuration import CopilotKitAgentConfig, CopilotKitConfig
from appkit_copilotkit_demo.catalog import A2UI, DEMOS, GENERATIVE_UI, TODOS, Demo
from appkit_copilotkit_demo.pages import (
    STYLESHEET,
    demos_page,
    load_demos,
    load_route_planner,
    route_planner_page,
)
from appkit_copilotkit_demo.setup import register_demo_agents
from appkit_copilotkit_demo.shared.threads import DemoThreadState


def _configured(demo: Demo) -> CopilotKitConfig:
    return CopilotKitConfig(agents={demo.agent_id: CopilotKitAgentConfig(model="test")})


def test_registers_every_demo() -> None:
    registry = AgentRegistry()
    register_demo_agents(registry, CopilotKitConfig())
    assert {agent.agent_id for agent in registry} == {
        "default",
        "route_planner",
        "sales_dashboard",
        "ui_designer",
        "a2ui_designer",
    }
    for demo in DEMOS:
        registration = registry.get(demo.agent_id)
        assert registration is not None
        assert registration.prepare_run is not None
        assert registration.a2ui is (demo is A2UI)


@pytest.mark.parametrize("demo", [GENERATIVE_UI, A2UI])
def test_a_configured_agent_replaces_the_demo_agent(demo: Demo) -> None:
    registry = AgentRegistry()
    register_demo_agents(registry, _configured(demo))
    assert registry.get(demo.agent_id) is None
    assert len(registry) == len(DEMOS) - 1


def test_a_demo_with_its_own_tools_is_not_replaced() -> None:
    registry = AgentRegistry()
    register_demo_agents(registry, _configured(TODOS))
    assert registry.get(TODOS.agent_id) is not None


def test_page_shows_one_tab_per_demo() -> None:
    page = str(demos_page())
    for demo in DEMOS:
        assert demo.label in page
    assert "copilotkit-demo" in page
    assert "CopilotKit Routes" in str(route_planner_page())


def test_pages_prepare_the_thread_first() -> None:
    first = DemoThreadState.ensure_session_key
    assert load_demos()[0] == first
    assert load_route_planner()[0] == first


def test_stylesheet_is_a_shared_asset() -> None:
    assert "copilotkit_demo.css" in STYLESHEET
