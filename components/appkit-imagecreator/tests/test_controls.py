"""Styles of the shared controls have to reach the browser and beat Mantine's."""

import pytest
import reflex as rx

from appkit_imagecreator.components.controls import (
    POPUP_BACKGROUND,
    POPUP_SHADOW,
    ghost_button,
    solid_button,
    solid_icon_button,
    themed_image,
)
from appkit_imagecreator.components.count import _count_option


def _props(component: rx.Component) -> dict[str, str]:
    return dict(prop.split(":", 1) for prop in component.render()["props"])


@pytest.mark.parametrize(
    "component",
    [
        ghost_button("x"),
        solid_button("x"),
        solid_icon_button("x"),
        themed_image(src="/x.png", border_radius="8px"),
    ],
)
def test_styles_have_a_higher_specificity_than_mantine(
    component: rx.Component,
) -> None:
    assert list(component.style) == ["&&"]


def test_button_color_is_a_style_and_not_an_attribute() -> None:
    props = _props(ghost_button("x", color="red"))

    assert "color" not in props
    assert '["color"] : "red"' in props["css"]


def test_image_attributes_are_not_turned_into_styles() -> None:
    props = _props(themed_image(src="/x.png", custom_attrs={"loading": "lazy"}))

    assert props["loading"] == '"lazy"'
    assert "loading" not in props.get("css", "")


@pytest.mark.parametrize("value", [POPUP_BACKGROUND, POPUP_SHADOW])
def test_popup_variables_have_a_light_mode_fallback(value: str) -> None:
    assert value.startswith("var(--")
    assert "," in value


def test_at_least_one_image_has_to_be_generated() -> None:
    slider = _count_option().children[0]

    assert _props(slider)["min"] == "1"
