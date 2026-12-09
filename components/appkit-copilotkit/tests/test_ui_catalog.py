"""The catalog of mn.* components that cards and models may use."""

import types
from typing import Literal

import pytest
import reflex as rx
from reflex.vars.base import Var

import appkit_mantine as mn
from appkit_copilotkit import UICatalog, default_catalog
from appkit_copilotkit.ui_catalog import DEFAULT_EXCLUDE, _type_name


@pytest.fixture(scope="module")
def catalog() -> UICatalog:
    return default_catalog()


class TestEntries:
    @pytest.mark.parametrize(
        "name",
        [
            "button", "card", "card.section", "text_input", "select", "checkbox",
            "slider", "date_input", "bar_chart", "donut_chart", "map",
            "map.marker", "table", "tabs.panel", "timeline", "icon", "rich_select",
        ],
    )  # fmt: skip
    def test_contains_mn_components(self, catalog: UICatalog, name: str) -> None:
        assert name in catalog

    @pytest.mark.parametrize("name", sorted(DEFAULT_EXCLUDE))
    def test_page_infrastructure_is_left_out(
        self, catalog: UICatalog, name: str
    ) -> None:
        assert name not in catalog

    def test_plain_functions_are_left_out(self, catalog: UICatalog) -> None:
        assert "theme_wrapper" not in catalog
        assert "create_theme" not in catalog

    def test_entry_knows_its_component(self, catalog: UICatalog) -> None:
        entry = catalog.get("card.section")
        assert entry is not None
        assert entry.component.__name__ == "CardSection"
        assert isinstance(entry.factory(), rx.Component)

    def test_custom_namespace_and_extras(self) -> None:
        module = types.ModuleType("fake")
        module.__all__ = ["badge", "helper", "card"]  # type: ignore[attr-defined]
        module.badge = mn.badge  # type: ignore[attr-defined]
        module.helper = lambda: None  # type: ignore[attr-defined]
        module.card = mn.card  # type: ignore[attr-defined]
        catalog = UICatalog.from_namespace(
            module, exclude={"card"}, extra={"icon": rx.icon}
        )
        assert catalog.names() == ["badge", "icon"]
        assert len(catalog) == 2


class TestBrowserSide:
    def test_libraries_include_every_mn_library(self, catalog: UICatalog) -> None:
        keys = catalog.library_keys()
        for key in (
            "@mantine/core",
            "@mantine/charts",
            "@mantine/dates",
            "appkit_mantine/maps_base/maps.jsx",
            "lucide-react",
            "react",
        ):
            assert key in keys
        assert any(lib.startswith("@mantine/core@") for lib in catalog.libraries())

    def test_custom_code_loads_the_css(self, catalog: UICatalog) -> None:
        code = "\n".join(catalog.custom_code())
        assert "@mantine/charts/styles.css" in code
        assert "@mantine/dates/styles.css" in code

    def test_lib_dependencies(self, catalog: UICatalog) -> None:
        deps = catalog.lib_dependencies()
        assert any(dep.startswith("maplibre-gl") for dep in deps)
        assert any(dep.startswith("recharts") for dep in deps)


class TestForModels:
    def test_overview_groups_by_library(self, catalog: UICatalog) -> None:
        overview = catalog.overview()
        assert "- @mantine/charts: " in overview
        assert "bar_chart" in overview
        assert "map.marker" in overview

    def test_describe_props_with_types_and_docs(self, catalog: UICatalog) -> None:
        described = catalog.describe(["map.marker", "button"])
        marker = described["map.marker"]["props"]
        assert marker["longitude"].startswith("int | float - Longitude")
        assert "variant" in described["button"]["props"]
        assert "'filled'" in described["button"]["props"]["variant"]

    def test_describe_hides_events_and_style_props(self, catalog: UICatalog) -> None:
        props = catalog.describe(["select"])["select"]["props"]
        assert "data" in props
        assert not any(name.startswith("on_") for name in props)
        assert "render_option" not in props
        assert "mt" not in catalog.describe(["bar_chart"])["bar_chart"]["props"]

    def test_describe_unknown(self, catalog: UICatalog) -> None:
        assert catalog.describe(["nope"]) == {
            "nope": {"error": "unknown component 'nope'"}
        }


@pytest.mark.parametrize(
    ("annotation", "expected"),
    [
        (Var[int], "int"),
        (Var[Literal["a", "b"]], "'a' | 'b'"),
        (Var[float | None], "float"),
        (Var[list[float]], "list[float]"),
    ],
)
def test_type_name(annotation: object, expected: str) -> None:
    assert _type_name(annotation) == expected
