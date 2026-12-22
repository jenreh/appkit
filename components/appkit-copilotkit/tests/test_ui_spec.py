"""Model-written UI specs built into mn.* components."""

import json
import types
from typing import Any

import pytest

import appkit_mantine as mn
from appkit_copilotkit import (
    UICatalog,
    UINode,
    UISpecError,
    build_component,
    default_catalog,
    is_card,
    render_ui_card,
)
from appkit_copilotkit.cards import ACTION_ATTR
from appkit_copilotkit.ui_spec import MAX_NODES

MAP = {
    "type": "map",
    "props": {"center": [9.9, 53.5], "zoom": 10},
    "children": [{"type": "map.marker", "props": {"longitude": 9.9, "latitude": 53.5}}],
}


def _tree(spec: dict[str, Any]) -> dict[str, Any]:
    tree = render_ui_card(spec)["tree"]
    assert isinstance(tree, dict)
    return tree


class TestBuild:
    def test_nested_layout_and_text(self) -> None:
        tree = _tree(
            {
                "type": "card",
                "props": {"with_border": True},
                "children": [
                    {"type": "title", "props": {"order": 4}, "children": ["Hi"]}
                ],
            }
        )
        assert (tree["$tag"], tree["props"]) == ("Card", {"withBorder": True})
        assert tree["children"][0]["children"] == ["Hi"]

    def test_icon_nodes_in_props_and_children(self) -> None:
        tree = _tree(
            {
                "type": "button",
                "props": {
                    "left_section": {
                        "type": "icon",
                        "children": ["send"],
                        "props": {"size": 16},
                    }
                },
                "children": [{"type": "icon", "children": ["euro"]}, "Pay"],
            }
        )
        assert tree["props"]["leftSection"]["$tag"] == "Send"
        assert tree["children"][0]["$lib"] == "lucide-react"
        assert tree["children"][1] == "Pay"

    def test_chart_map_and_dates(self) -> None:
        tree = _tree(
            {
                "type": "stack",
                "children": [
                    {
                        "type": "bar_chart",
                        "props": {
                            "h": 200,
                            "data": [{"m": "Jan", "v": 1}],
                            "data_key": "m",
                            "series": [{"name": "v"}],
                        },
                    },
                    {"type": "box", "props": {"h": 240}, "children": [MAP]},
                    {"type": "date_input", "props": {"name": "day", "label": "Day"}},
                ],
            }
        )
        chart, box, date = tree["children"]
        assert chart["props"]["dataKey"] == "m"
        assert box["children"][0]["children"][0]["$tag"] == "MapMarker"
        assert (date["$lib"], date["$input"]) == ("@mantine/dates", True)

    def test_name_on_inputs_without_a_name_prop(self) -> None:
        tree = _tree(
            {"type": "slider", "props": {"name": "people", "min": 1, "max": 9}}
        )
        assert tree["props"]["name"] == "people"
        assert tree["$input"] is True

    def test_actions(self) -> None:
        tree = _tree(
            {
                "type": "group",
                "children": [
                    {
                        "type": "button",
                        "children": ["Send"],
                        "action": {"kind": "submit", "message": "Order"},
                    },
                    {
                        "type": "button",
                        "children": ["No"],
                        "action": {"kind": "message", "message": "No thanks"},
                    },
                ],
            }
        )
        submit, reply = (json.loads(b["props"][ACTION_ATTR]) for b in tree["children"])
        assert submit == {"kind": "submit", "message": "Order"}
        assert reply == {"kind": "message", "message": "No thanks"}

    def test_accepts_models_and_dicts(self) -> None:
        node = UINode(type="badge", children=["x"])
        assert build_component(node).tag == "Badge"
        assert build_component({"type": "badge"}, default_catalog()).tag == "Badge"

    def test_payload(self) -> None:
        payload = render_ui_card({"type": "text", "children": ["x"]}, "A text")
        assert is_card(payload)
        assert payload["summary"] == "A text"


class TestReactStyle:
    """Small models often write children as React does."""

    @pytest.mark.parametrize(
        "spec",
        [
            {"type": "card", "props": {"children": [{"type": "text", "props": "Hi"}]}},
            {"type": "card", "children": {"type": "text", "children": "Hi"}},
            {"type": "card", "props": [{"type": "text", "props": ["Hi"]}]},
        ],
    )
    def test_children_are_found(self, spec: dict[str, Any]) -> None:
        expected = {"type": "card", "children": [{"type": "text", "children": ["Hi"]}]}
        assert _tree(spec) == _tree(expected)

    def test_other_props_stay(self) -> None:
        node = UINode.model_validate(
            {"type": "text", "props": {"size": "sm", "children": "Hi"}}
        )
        assert (node.props, node.children) == ({"size": "sm"}, ["Hi"])

    def test_children_given_twice_are_not_lost(self) -> None:
        spec = {"type": "card", "props": {"children": ["a"]}, "children": ["b"]}
        with pytest.raises(UISpecError, match="unknown prop 'children'"):
            build_component(spec)


class TestMapStructure:
    MARKER: dict[str, Any] = {
        "type": "map.marker",
        "props": {"longitude": 9.9, "latitude": 53.5},
    }

    def test_marker_outside_the_map(self) -> None:
        spec = {"type": "box", "props": {"h": 260}, "children": [self.MARKER]}
        with pytest.raises(UISpecError, match=r"'map\.marker' must be inside a 'map'"):
            build_component(spec)

    def test_tooltip_outside_a_marker(self) -> None:
        tooltip = {"type": "marker.tooltip", "children": ["x"]}
        spec = {"type": "map", "props": {"center": [9, 53]}, "children": [tooltip]}
        with pytest.raises(UISpecError, match=r"must be inside a 'map\.marker'"):
            build_component(spec)

    @pytest.mark.parametrize("others", [[], [{"type": "marker.tooltip"}]])
    def test_marker_without_content_gets_the_default_pin(
        self, others: list[dict[str, Any]]
    ) -> None:
        pin = {"type": "marker.content"}
        bare = MAP | {"children": [self.MARKER | {"children": others}]}
        explicit = MAP | {"children": [self.MARKER | {"children": [pin, *others]}]}
        assert _tree(bare) == _tree(explicit)

    def test_nested_markers_build(self) -> None:
        tooltip = {"type": "marker.tooltip", "children": ["x"]}
        marker = self.MARKER | {"children": [tooltip]}
        assert is_card(render_ui_card(MAP | {"children": [marker]}))


class TestErrors:
    @pytest.mark.parametrize(
        ("spec", "message"),
        [
            (
                {"type": "buton"},
                "root: unknown component 'buton'; did you mean button?",
            ),
            (
                {"type": "button", "props": {"colr": "red"}},
                "unknown prop 'colr'; did you mean color?",
            ),
            (
                {"type": "button", "props": {"on_click": "x"}},
                "event props like 'on_click'",
            ),
            ({"type": "slider", "props": {"min": "abc"}}, "root (slider): Invalid var"),
            (
                {"type": "button", "action": {"kind": "message"}},
                "root.action: a 'message' action",
            ),
            (
                {"type": "stack", "children": [{"type": "text"}, {"type": "nope"}]},
                "root.children[1]: unknown",
            ),
            (
                {
                    "type": "badge",
                    "props": {"left_section": {"type": "nope", "props": {}}},
                },
                "unknown",
            ),
        ],
    )
    def test_messages_name_the_node(self, spec: dict[str, Any], message: str) -> None:
        with pytest.raises(UISpecError) as error:
            render_ui_card(spec)
        assert message in str(error.value)

    def test_too_many_nodes(self) -> None:
        spec = {"type": "stack", "children": [{"type": "text"}] * (MAX_NODES + 1)}
        with pytest.raises(UISpecError, match="too large"):
            render_ui_card(spec)

    def test_card_errors_become_spec_errors(self) -> None:
        catalog = UICatalog.from_namespace(
            types.ModuleType("empty"), extra={"autoscroll": mn.scroll_area.autoscroll}
        )
        # The component needs a ref (a state var): it cannot be a card.
        with pytest.raises(UISpecError, match="not a literal value"):
            render_ui_card({"type": "autoscroll"}, catalog=catalog)

    def test_every_catalog_component_can_be_a_card(self) -> None:
        catalog = default_catalog()
        for name in catalog.names():
            if name == "icon":
                continue
            spec: dict[str, Any] = {"type": name}
            if name.startswith("marker."):
                spec = {"type": "map.marker", "children": [spec]}
            if name.startswith(("map.", "marker.")):
                spec = {"type": "map", "children": [spec]}
            render_ui_card(spec, catalog=catalog)
