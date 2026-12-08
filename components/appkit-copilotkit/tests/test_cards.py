"""mn.* components turned into card payloads for the chat."""

import json

import pytest
import reflex as rx

import appkit_mantine as mn
from appkit_copilotkit import CardError, card_payload, is_card
from appkit_copilotkit.cards import CARD_MARKER, component_tree


class _Counter(rx.State):
    count: int = 0


class TestComponentTree:
    def test_mantine_props_and_text(self) -> None:
        tree = component_tree(
            mn.card(mn.text("Revenue", fw=600), with_border=True, padding="md")
        )
        assert tree == {
            "$tag": "Card",
            "$lib": "core",
            "props": {"withBorder": True, "padding": "md"},
            "children": [
                {
                    "$tag": "Text",
                    "$lib": "core",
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
        assert (tree["$tag"], tree["$lib"]) == ("BarChart", "charts")
        assert tree["props"]["data"] == rows
        assert tree["props"]["dataKey"] == "m"

    def test_component_props_become_nodes(self) -> None:
        tree = component_tree(mn.badge("x", left_section=rx.icon("euro", size=12)))
        assert isinstance(tree, dict)
        icon = tree["props"]["leftSection"]
        assert (icon["$tag"], icon["$lib"], icon["props"]) == (
            "Euro",
            "icon",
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
        assert (panel["$tag"], panel["$lib"]) == ("Tabs.Panel", "core")
        assert (div["$tag"], div["$lib"]) == ("div", "html")
        assert div["props"]["css"] == {"color": "red"}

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


class TestPayload:
    def test_payload_is_json_and_recognized(self) -> None:
        payload = card_payload(mn.text("hi"), summary="Greeting")
        assert payload[CARD_MARKER] == 1
        assert payload["summary"] == "Greeting"
        assert is_card(json.loads(json.dumps(payload)))

    @pytest.mark.parametrize("value", [None, "text", {}, {CARD_MARKER: 2}])
    def test_other_values_are_no_cards(self, value: object) -> None:
        assert not is_card(value)
