"""The image size is picked from a Mantine menu."""

import reflex as rx

from appkit_imagecreator.components.image_props import image_props_popup
from appkit_imagecreator.state import SIZE_OPTIONS, ImageGalleryState
from appkit_mantine.menu import Menu, MenuRadioGroup, MenuRadioItem


def _find[T: rx.Component](component: rx.Component, kind: type[T]) -> list[T]:
    found = [component] if isinstance(component, kind) else []
    for child in component.children:
        if isinstance(child, rx.Component):
            found += _find(child, kind)
    return found


def test_every_size_is_a_radio_item_of_the_menu() -> None:
    (menu,) = _find(image_props_popup(), Menu)
    (group,) = _find(menu, MenuRadioGroup)

    values = [item.value._var_value for item in _find(group, MenuRadioItem)]

    assert values == [option["label"] for option in SIZE_OPTIONS]


def test_picking_a_size_updates_the_state() -> None:
    (group,) = _find(image_props_popup(), MenuRadioGroup)

    assert "selected_size" in str(group.value)
    assert "set_selected_size" in str(group.event_triggers["on_change"])


def test_the_check_icon_is_imported() -> None:
    imports = image_props_popup()._get_all_imports()

    tags = {
        var.tag
        for library, imported in imports.items()
        if library.startswith("lucide-react")
        for var in imported
    }

    assert "Check" in tags


def test_the_default_size_is_one_of_the_options() -> None:
    fields = ImageGalleryState.get_fields()
    default = {
        "label": fields["selected_size"].default,
        "width": fields["selected_width"].default,
        "height": fields["selected_height"].default,
    }

    assert default in [{key: option[key] for key in default} for option in SIZE_OPTIONS]
