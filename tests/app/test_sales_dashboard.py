"""Synthetic sales data and dashboard building for the dashboard example."""

import pytest

from app.sales_dashboard import (
    ALL_REGIONS,
    MONTHS,
    REGION_NAMES,
    DashboardState,
    build_dashboard,
    describe,
    find_region,
    format_money,
    region_in_text,
    unknown_region_message,
    year_error,
)


class TestRegions:
    @pytest.mark.parametrize(
        ("name", "region"),
        [
            ("Europe", "Europe"),
            ("  EMEA ", "Europe"),
            ("asien", "Asia Pacific"),
            ("latam", "Latin America"),
            ("global", ALL_REGIONS),
            ("all regions", ALL_REGIONS),
            ("Atlantis", None),
        ],
    )
    def test_find_region(self, name: str, region: str | None) -> None:
        assert find_region(name) == region

    @pytest.mark.parametrize(
        ("text", "region"),
        [
            ("dashboard for north america 2025", "North America"),
            ("umsatz in asien", "Asia Pacific"),
            ("show all of it", ALL_REGIONS),
            ("show us the dashboard", None),
            ("hello", None),
        ],
    )
    def test_region_in_text(self, text: str, region: str | None) -> None:
        assert region_in_text(text) == region

    def test_unknown_region_lists_the_regions(self) -> None:
        message = unknown_region_message("Mars")
        assert message.startswith("I don't know the region Mars.")
        assert all(name in message for name in REGION_NAMES)


class TestBuild:
    def test_dashboard_contents(self) -> None:
        dashboard = build_dashboard("Europe", 2025, "bar")
        assert (dashboard.region, dashboard.year, dashboard.chart_type) == (
            "Europe",
            2025,
            "bar",
        )
        assert [kpi.label for kpi in dashboard.kpis] == [
            "Revenue",
            "Orders",
            "Avg. order",
            "Best month",
        ]
        assert [point.month for point in dashboard.monthly] == list(MONTHS)
        assert [share.name for share in dashboard.products] == [
            "Cloud",
            "Licenses",
            "Services",
            "Support",
        ]
        values = [share.value for share in dashboard.regions]
        assert values == sorted(values, reverse=True)
        assert len(values) == len(REGION_NAMES) - 1

    def test_growth_against_previous_year(self) -> None:
        dashboard = build_dashboard("Asia Pacific", 2026)
        revenue = dashboard.kpis[0]
        assert revenue.delta_pct is not None
        assert revenue.delta_pct > 10
        assert all(p.revenue > p.previous for p in dashboard.monthly[:1])

    def test_all_regions_is_the_sum(self) -> None:
        total = build_dashboard(ALL_REGIONS, 2026).monthly[0].revenue
        parts = sum(
            build_dashboard(name, 2026).monthly[0].revenue for name in REGION_NAMES[1:]
        )
        assert total == pytest.approx(parts, abs=0.5)

    def test_is_deterministic(self) -> None:
        assert build_dashboard("Europe", 2024) == build_dashboard("Europe", 2024)


class TestFormatting:
    @pytest.mark.parametrize(
        ("value", "label"), [(840.4, "€840k"), (1000, "€1.0M"), (5612, "€5.6M")]
    )
    def test_format_money(self, value: float, label: str) -> None:
        assert format_money(value) == label

    def test_describe(self) -> None:
        text = describe(build_dashboard("Europe", 2025))
        assert text.startswith("Europe 2025: revenue €")
        assert "vs 2024" in text
        assert "Top product: Cloud (42% of revenue)." in text

    def test_describe_empty(self) -> None:
        assert describe(DashboardState()) == "There is no dashboard yet."

    @pytest.mark.parametrize(
        ("year", "ok"), [(2019, False), (2020, True), (2027, False)]
    )
    def test_year_error(self, year: int, ok: bool) -> None:
        assert (year_error(year) is None) is ok
