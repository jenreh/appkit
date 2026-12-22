"""Specs, shared-state helpers and the rendered component props."""

import types

import pytest
import reflex as rx
from pydantic import BaseModel
from pydantic_ai.ui import StateDeps

import appkit_copilotkit
from appkit_auth.users import User
from appkit_copilotkit import (
    CardRenderSpec,
    FrontendToolSpec,
    HitlOption,
    HitlSpec,
    ToolRenderSpec,
    UICatalog,
    components,
)
from appkit_copilotkit import copilotkit as ck
from appkit_copilotkit.backend.runtime import (
    state_deps_factory,
    state_snapshot,
    with_state_snapshot,
)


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
        props = _props(ck())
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

    def test_card_renderers_load_the_cards_module(self) -> None:
        component = ck.card_renderers([CardRenderSpec(name="c", title="Card")])
        assert '["title"] : "Card"' in _props(component)
        assert component.library.endswith("copilotkit_cards.jsx")
        deps = component.lib_dependencies
        for package in ("recharts@", "maplibre-gl@", "lucide-react@"):
            assert any(d.startswith(package) for d in deps)
        assert "renderers:[]" in _props(ck.card_renderers())

    def test_card_renderers_load_every_catalog_library(self) -> None:
        component = ck.card_renderers(agent_id="designer")
        props = _props(component)
        assert '"@mantine/dates": () => import("@mantine/dates")' in props
        assert (
            '"appkit_mantine/maps_base/maps.jsx": () => '
            'import("$/public/external/appkit_mantine/maps_base/maps.jsx")'
        ) in props
        assert 'agentId:"designer"' in props
        deps = component.lib_dependencies
        assert any(d.startswith("@mantine/dates@") for d in deps)
        assert not any(d.startswith("$/") for d in deps)
        code = "\n".join(component._get_all_custom_code())
        assert "@mantine/charts/styles.css" in code
        assert "@mantine/dates/styles.css" in code

    def test_card_renderers_with_a_smaller_catalog(self) -> None:
        catalog = UICatalog.from_namespace(types.ModuleType("empty"))
        props = _props(ck.card_renderers(catalog=catalog))
        assert props.startswith('components:({"react": () => import("react")})')
        assert "@mantine/dates" not in props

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


class TestNamespace:
    @pytest.mark.parametrize(
        ("member", "component"),
        [
            ("provider", components.CopilotKitProvider),
            ("chat", components.CopilotChat),
            ("sidebar", components.CopilotSidebar),
            ("popup", components.CopilotPopup),
            ("frontend_tools", components.FrontendTools),
            ("agent_context", components.AgentContext),
            ("agent_state_sync", components.AgentStateSync),
            ("run_events", components.RunEvents),
            ("chat_suggestions", components.ChatSuggestions),
            ("tool_renderers", components.ToolRenderers),
            ("card_renderers", components.CardRenderers),
            ("human_in_the_loop", components.HumanInTheLoop),
            ("default_tool_renderer", components.DefaultToolRenderer),
        ],
    )
    def test_members_create_their_component(self, member: str, component: type) -> None:
        assert isinstance(getattr(ck, member)(), component)

    def test_a_frame_hides_its_placeholder_once_a_chat_is_there(self) -> None:
        frame = str(ck.loading_frame(rx.text("chat"), h="100%").render())
        assert "data-chat-placeholder" in frame
        assert ":has([data-copilotkit])" in frame
        own = str(ck.loading_frame(placeholder=rx.text("wait")).render())
        assert "wait" in own

    def test_thread_preload_uses_the_runtime_of_the_provider(self) -> None:
        preload = str(ck.thread_preload(agent_id="demo", thread_ids=["t1"]).render())
        assert "ThreadPreload" in str(preload)
        assert components.default_runtime_url() in preload
        assert '"t1"' in preload

    def test_call_is_the_provider(self) -> None:
        assert isinstance(ck(), components.CopilotKitProvider)
        assert isinstance(ck, components.CopilotKitNamespace)

    def test_package_has_no_other_lazy_attributes(self) -> None:
        with pytest.raises(AttributeError, match="no attribute 'nope'"):
            _ = appkit_copilotkit.nope
