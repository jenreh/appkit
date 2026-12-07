"""Specs, shared-state helpers and the rendered component props."""

from pydantic import BaseModel
from pydantic_ai.ui import StateDeps

import appkit_copilotkit.components as ck
from appkit_copilotkit import FrontendToolSpec, HitlOption, HitlSpec, ToolRenderSpec
from appkit_copilotkit.backend.runtime import (
    state_deps_factory,
    state_snapshot,
    with_state_snapshot,
)
from appkit_user.authentication.backend.models import User


class Counter(BaseModel):
    count: int = 0


def _props(component: object) -> str:
    return " ".join(component.render()["props"])


class TestSpecs:
    def test_hitl_defaults_to_approve_reject(self) -> None:
        spec = HitlSpec(name="confirm")
        assert [o.value for o in spec.options] == ["approved", "rejected"]
        assert spec.follow_up is True

    def test_tool_render_spec_defaults(self) -> None:
        spec = ToolRenderSpec(name="t")
        assert spec.arg_fields is None
        assert spec.show_result is True

    def test_hitl_option_value_can_be_json(self) -> None:
        option = HitlOption(label="Pick", value={"choice": 1})
        assert option.model_dump()["value"] == {"choice": 1}


class TestStateHelpers:
    def test_snapshot_event(self) -> None:
        event = state_snapshot(Counter(count=2))
        assert event.snapshot == {"count": 2}

    def test_tool_return_carries_snapshot(self) -> None:
        result = with_state_snapshot("done", Counter(count=3))
        assert result.return_value == "done"
        assert result.metadata[0].snapshot == {"count": 3}

    def test_deps_factory_gives_fresh_state(self) -> None:
        factory = state_deps_factory(Counter)
        user = User(id=1, name="A", is_verified=True)
        first, second = factory(user), factory(user)
        assert isinstance(first, StateDeps)
        assert first.state == Counter()
        assert first.state is not second.state


class TestComponents:
    def test_provider_defaults(self) -> None:
        props = _props(ck.copilotkit_provider())
        assert 'runtimeUrl:"' in props
        assert "/api/copilotkit" in props
        assert 'agentId:"default"' in props

    def test_frontend_tools_timeout_from_config(self) -> None:
        props = _props(ck.frontend_tools([FrontendToolSpec(name="t")]))
        assert "timeoutMs:60000" in props
        assert '["name"] : "t"' in props

    def test_renderers_and_hitl_serialize_specs(self) -> None:
        assert '["title"] : "Time"' in _props(
            ck.tool_renderers([ToolRenderSpec(name="t", title="Time")])
        )
        assert '["message_field"] : "q"' in _props(
            ck.human_in_the_loop([HitlSpec(name="c", message_field="q")])
        )
        assert "specs:[]" in _props(ck.human_in_the_loop())

    def test_cards_mount_mantine_provider(self) -> None:
        component = ck.tool_renderers([])
        assert (44, "MantineProvider") in component._get_all_app_wrap_components()

    def test_hook_components_render(self) -> None:
        assert 'available:"always"' in _props(
            ck.chat_suggestions(suggestions=[], available="always")
        )
        assert ck.default_tool_renderer().render()["name"] == "DefaultToolRenderer"
        assert 'agentId:"a"' in _props(ck.run_events(agent_id="a"))
        assert '["n"] : 1' in _props(ck.agent_state_sync(state={"n": 1}))
