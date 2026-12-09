"""mn.* components turned into card payloads for the chat."""

import json

import pytest
import reflex as rx

import appkit_mantine as mn
from appkit_copilotkit import CardError, card_action, card_payload, is_card
from appkit_copilotkit.cards import (
    ACTION_ATTR,
    CARD_MARKER,
    component_tree,
    library_key,
)


class _Counter(rx.State):
    count: int = 0


class TestComponentTree:
    def test_mantine_props_and_text(self) -> None:
        tree = component_tree(
            mn.card(mn.text("Revenue", fw=600), with_border=True, padding="md")
        )
        assert tree == {
            "$tag": "Card",
            "$lib": "@mantine/core",
            "props": {"withBorder": True, "padding": "md"},
            "children": [
                {
                    "$tag": "Text",
                    "$lib": "@mantine/core",
                    "props": {"fw": 600},
                    "children": ["Revenue"],
                }
            ],
        }

    def test_charts_keep_their_data(self) -> None:
        rows = [{"m": "Jan", "v": 1}]
        tree = component_tree(
            mn.bar_chart(data=rows, data_key="m", series=[{"name": "v"}], h=200)
        )
        assert isinstance(tree, dict)
        assert (tree["$tag"], tree["$lib"]) == ("BarChart", "@mantine/charts")
        assert tree["props"]["data"] == rows
        assert tree["props"]["dataKey"] == "m"

    def test_component_props_become_nodes(self) -> None:
        tree = component_tree(mn.badge("x", left_section=rx.icon("euro", size=12)))
        assert isinstance(tree, dict)
        icon = tree["props"]["leftSection"]
        assert (icon["$tag"], icon["$lib"], icon["props"]) == (
            "Euro",
            "lucide-react",
            {"size": 12},
        )

    def test_dotted_tags_html_and_fragments(self) -> None:
        tree = component_tree(
            rx.fragment(
                mn.tabs.panel("p", value="a"),
                rx.el.div("plain", style={"color": "red"}),
            )
        )
        assert isinstance(tree, dict)
        assert tree["$lib"] == "react"
        panel, div = tree["children"]
        assert (panel["$tag"], panel["$lib"]) == ("Tabs.Panel", "@mantine/core")
        assert (div["$tag"], div["$lib"]) == ("div", "html")
        assert div["props"]["css"] == {"color": "red"}

    def test_other_mantine_libraries(self) -> None:
        tree = component_tree(
            mn.stack(
                mn.date_input(label="Date"),
                mn.map(mn.map.marker(longitude=9.9, latitude=53.5), zoom=9),
            )
        )
        assert isinstance(tree, dict)
        date, map_ = tree["children"]
        assert date["$lib"] == "@mantine/dates"
        assert map_["$lib"] == "appkit_mantine/maps_base/maps.jsx"
        assert map_["children"][0]["$tag"] == "MapMarker"

    def test_named_inputs_are_marked(self) -> None:
        named = component_tree(mn.text_input(name="city", label="City"))
        unnamed = component_tree(mn.text_input(label="City"))
        no_input = component_tree(mn.avatar(name="Jens Doe"))
        assert isinstance(named, dict)
        assert isinstance(unnamed, dict)
        assert isinstance(no_input, dict)
        assert named["$input"] is True
        assert "$input" not in unnamed
        assert "$input" not in no_input

    def test_actions_are_props(self) -> None:
        tree = component_tree(
            mn.button("Book", custom_attrs=card_action("submit", "Booking"))
        )
        assert isinstance(tree, dict)
        action = json.loads(tree["props"][ACTION_ATTR])
        assert action == {"kind": "submit", "message": "Booking"}

    def test_libraries_can_be_narrowed(self) -> None:
        with pytest.raises(CardError, match="cards support"):
            component_tree(mn.bar_chart(data=[]), libraries={"@mantine/core"})

    def test_numbers_in_text(self) -> None:
        tree = component_tree(mn.text(42))
        assert isinstance(tree, dict)
        assert tree["children"] == ["42"]


class TestRejected:
    def test_event_handlers(self) -> None:
        with pytest.raises(CardError, match="on_click"):
            component_tree(mn.button("x", on_click=rx.console_log("y")))

    def test_state_vars(self) -> None:
        with pytest.raises(CardError, match="not a literal value"):
            component_tree(mn.text("n", size=_Counter.count.to_string()))

    def test_unknown_html(self) -> None:
        with pytest.raises(CardError, match="<script>"):
            component_tree(rx.el.script("x"))

    def test_other_libraries(self) -> None:
        with pytest.raises(CardError, match="cards support"):
            component_tree(rx.code_block("x"))


class TestHelpers:
    @pytest.mark.parametrize(
        ("library", "key"),
        [
            ("@mantine/core@9.7.3", "@mantine/core"),
            ("lucide-react@1.26.0", "lucide-react"),
            ("react", "react"),
            (
                "$/public/external/appkit_mantine/maps_base/maps.jsx",
                "appkit_mantine/maps_base/maps.jsx",
            ),
        ],
    )
    def test_library_key(self, library: str, key: str) -> None:
        assert library_key(library) == key

    def test_message_action_needs_text(self) -> None:
        with pytest.raises(CardError, match="message text"):
            card_action("message")

    def test_message_action(self) -> None:
        attrs = card_action("message", "Yes please")
        assert json.loads(attrs[ACTION_ATTR]) == {
            "kind": "message",
            "message": "Yes please",
        }


class TestPayload:
    def test_payload_is_json_and_recognized(self) -> None:
        payload = card_payload(mn.text("hi"), summary="Greeting")
        assert payload[CARD_MARKER] == 1
        assert payload["summary"] == "Greeting"
        assert is_card(json.loads(json.dumps(payload)))

    @pytest.mark.parametrize("value", [None, "text", {}, {CARD_MARKER: 2}])
    def test_other_values_are_no_cards(self, value: object) -> None:
        assert not is_card(value)
