"""Sales dashboard chat cards (mn.* trees) and the example thread ids."""

from typing import Any

import pytest

from appkit_copilotkit import card_payload
from appkit_copilotkit.cards import component_tree

from app.pages.examples.copilotkit_threads import CopilotKitThreadState, thread_id
from app.sales_cards import CARD_TOPICS, card_summary, sales_card
from app.sales_dashboard import ALL_REGIONS, build_dashboard

DASHBOARD = build_dashboard("Europe", 2025)


def _tree(topic: str, kind: str | None = None) -> dict[str, Any]:
    tree = component_tree(sales_card(DASHBOARD, topic, kind))  # type: ignore[arg-type]
    assert isinstance(tree, dict)
    return tree


def _find(node: Any, tag: str) -> list[dict[str, Any]]:
    """All nodes with this tag, children and node-valued props included."""
    if not isinstance(node, dict):
        return []
    found = [node] if node.get("$tag") == tag else []
    for child in [*node.get("children", []), *node.get("props", {}).values()]:
        found += _find(child, tag)
    return found


@pytest.mark.parametrize("topic", CARD_TOPICS)
@pytest.mark.parametrize("kind", [None, "bar", "pie"])
def test_every_card_serializes(topic: str, kind: str | None) -> None:
    payload = card_payload(sales_card(DASHBOARD, topic, kind), summary="s")  # type: ignore[arg-type]
    assert payload["tree"]["$tag"] == "Card"


@pytest.mark.parametrize(
    ("kind", "chart"),
    [(None, "LineChart"), ("bar", "BarChart"), ("area", "AreaChart")],
)
def test_monthly_chart_kind(kind: str | None, chart: str) -> None:
    (node,) = _find(_tree("monthly", kind), chart)
    assert node["props"]["dataKey"] == "month"
    labels = [series["label"] for series in node["props"]["series"]]
    assert labels == ["2025", "2024"]


def test_monthly_header_shows_the_change() -> None:
    badges = _find(_tree("monthly"), "Badge")
    assert badges[0]["children"][0].endswith("%")


@pytest.mark.parametrize(("kind", "chart"), [(None, "DonutChart"), ("pie", "PieChart")])
def test_products_chart_and_table(kind: str | None, chart: str) -> None:
    tree = _tree("products", kind)
    assert _find(tree, chart)
    (table,) = _find(tree, "Table")
    assert table["props"]["data"]["head"] == ["Product", "Revenue", "Share"]
    assert len(table["props"]["data"]["body"]) == len(DASHBOARD.products)


@pytest.mark.parametrize(("kind", "chart"), [(None, "BarsList"), ("bar", "BarChart")])
def test_regions_chart(kind: str | None, chart: str) -> None:
    (node,) = _find(_tree("regions", kind), chart)
    assert node["props"]["data"][0]["name"] == DASHBOARD.regions[0].name


def test_kpis_grid_has_a_tile_per_kpi() -> None:
    (grid,) = _find(_tree("kpis"), "SimpleGrid")
    assert len(grid["children"]) == len(DASHBOARD.kpis)


def test_icons_are_lucide() -> None:
    icons = _find(_tree("kpis"), "Gauge")
    assert icons
    assert icons[0]["$lib"] == "lucide-react"


def test_summary() -> None:
    assert card_summary(DASHBOARD, "kpis") == "Key figures · Europe · 2025"
    empty_regions = build_dashboard(ALL_REGIONS, 2025)
    assert card_summary(empty_regions, "regions").startswith("Revenue by region")


class _ThreadStub:
    session_key = ""


def test_thread_state_keeps_and_renews_its_key() -> None:
    state = _ThreadStub()
    ensure = CopilotKitThreadState.__dict__["ensure_session_key"].fn
    renew = CopilotKitThreadState.__dict__["new_conversation"].fn
    ensure(state)
    first = state.session_key
    assert len(first) == 32
    assert state.is_new
    ensure(state)
    assert state.session_key == first
    assert not state.is_new
    renew(state)
    assert state.session_key not in {"", first}
    assert state.is_new


def test_thread_id_names_the_agent() -> None:
    assert thread_id("sales").startswith("sales-")
