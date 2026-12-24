"""Chat cards of the sales dashboard, built with ``mn.*`` components.

The dashboard agent's ``show_card`` tool sends one of these as a chat answer
(``card_payload``); ``ck.card_renderers`` draws it in the message.
"""

from typing import Any, Literal

import reflex as rx

import appkit_mantine as mn
from appkit_copilotkit_demo.sales_dashboard.data import (
    DashboardState,
    Kpi,
    format_money,
)

CardTopic = Literal["monthly", "products", "regions", "kpis"]
CardKind = Literal["area", "bar", "line", "donut", "pie"]
CARD_TOPICS: tuple[CardTopic, ...] = ("monthly", "products", "regions", "kpis")
CHART_HEIGHT = 220


def _header(icon: str, title: str, subtitle: str, badge: rx.Component) -> rx.Component:
    return mn.group(
        mn.group(
            mn.theme_icon(
                rx.icon(icon, size=18), variant="light", radius="md", size="lg"
            ),
            mn.stack(
                mn.text(title, fw=600, size="sm"),
                mn.text(subtitle, size="xs", c="dimmed"),
                gap=0,
            ),
            gap="sm",
            wrap="nowrap",
        ),
        badge,
        justify="space-between",
        wrap="nowrap",
        align="flex-start",
    )


def _card(*children: rx.Component) -> rx.Component:
    return mn.card(
        mn.stack(*children, gap="sm"), with_border=True, padding="md", radius="md"
    )


def _delta_badge(delta_pct: float | None) -> rx.Component:
    if delta_pct is None:
        return mn.badge("n/a", variant="light", color="gray")
    color = "teal" if delta_pct >= 0 else "red"
    return mn.badge(f"{delta_pct:+.1f}%", variant="light", color=color)


def _place(dashboard: DashboardState) -> str:
    return f"{dashboard.region} · {dashboard.year}"


def _monthly_card(dashboard: DashboardState, kind: CardKind | None) -> rx.Component:
    chart = {"bar": mn.bar_chart, "area": mn.area_chart}.get(kind or "", mn.line_chart)
    revenue = sum(point.revenue for point in dashboard.monthly)
    previous = sum(point.previous for point in dashboard.monthly)
    props: dict[str, Any] = {} if chart is mn.bar_chart else {"curve_type": "monotone"}
    return _card(
        _header(
            "chart-line",
            "Monthly revenue",
            f"{_place(dashboard)} vs {dashboard.year - 1}",
            _delta_badge((revenue - previous) / previous * 100 if previous else None),
        ),
        chart(
            data=[point.model_dump() for point in dashboard.monthly],
            data_key="month",
            series=[
                {"name": "revenue", "label": str(dashboard.year), "color": "blue.6"},
                {
                    "name": "previous",
                    "label": str(dashboard.year - 1),
                    "color": "gray.5",
                },
            ],
            h=CHART_HEIGHT,
            unit=" k€",
            with_legend=True,
            y_axis_props={"width": 72},
            **props,
        ),
        mn.text(f"Total {format_money(revenue)}", size="xs", c="dimmed"),
    )


def _products_card(dashboard: DashboardState, kind: CardKind | None) -> rx.Component:
    rows = [share.model_dump() for share in dashboard.products]
    total = sum(share.value for share in dashboard.products) or 1
    chart = mn.pie_chart if kind == "pie" else mn.donut_chart
    return _card(
        _header(
            "chart-pie",
            "Revenue by product",
            _place(dashboard),
            mn.badge(format_money(total), variant="light"),
        ),
        mn.center(
            chart(data=rows, size=160, with_tooltip=True, tooltip_data_source="segment")
        ),
        mn.table(
            data={
                "head": ["Product", "Revenue", "Share"],
                "body": [
                    [
                        share.name,
                        format_money(share.value),
                        f"{share.value / total:.0%}",
                    ]
                    for share in dashboard.products
                ],
            },
            striped=True,
            vertical_spacing="xs",
        ),
    )


def _regions_card(dashboard: DashboardState, kind: CardKind | None) -> rx.Component:
    rows = [share.model_dump() for share in dashboard.regions]
    leader = dashboard.regions[0].name if dashboard.regions else "n/a"
    body = (
        mn.bar_chart(
            data=rows,
            data_key="name",
            series=[{"name": "value", "label": "Revenue", "color": "blue.6"}],
            h=CHART_HEIGHT,
            unit=" k€",
            y_axis_props={"width": 72},
        )
        if kind == "bar"
        else mn.bars_list(data=rows, bar_height=24, bar_gap="sm", value_label="k€")
    )
    return _card(
        _header(
            "globe",
            "Revenue by region",
            str(dashboard.year),
            mn.badge(f"Top: {leader}", variant="light", color="grape"),
        ),
        body,
    )


def _kpi_tile(kpi: Kpi, year: int) -> rx.Component:
    return mn.paper(
        mn.text(kpi.label, size="xs", c="dimmed", tt="uppercase", fw=600),
        mn.text(kpi.value, size="lg", fw=700),
        mn.group(
            _delta_badge(kpi.delta_pct),
            mn.text(f"vs {year - 1}", size="xs", c="dimmed"),
            gap=4,
        )
        if kpi.delta_pct is not None
        else mn.text(f"in {year}", size="xs", c="dimmed"),
        with_border=True,
        p="sm",
        radius="md",
    )


def _kpis_card(dashboard: DashboardState, _kind: CardKind | None) -> rx.Component:
    return _card(
        _header(
            "gauge",
            "Key figures",
            _place(dashboard),
            mn.badge(f"{len(dashboard.kpis)} KPIs", variant="light"),
        ),
        mn.simple_grid(
            *[_kpi_tile(kpi, dashboard.year) for kpi in dashboard.kpis],
            cols=2,
            spacing="xs",
        ),
    )


_BUILDERS = {
    "monthly": _monthly_card,
    "products": _products_card,
    "regions": _regions_card,
    "kpis": _kpis_card,
}
_TITLES = {
    "monthly": "Monthly revenue",
    "products": "Revenue by product",
    "regions": "Revenue by region",
    "kpis": "Key figures",
}


def sales_card(
    dashboard: DashboardState, topic: CardTopic, kind: CardKind | None = None
) -> rx.Component:
    """One part of a built dashboard as a chat card."""
    return _BUILDERS[topic](dashboard, kind)


def card_summary(dashboard: DashboardState, topic: CardTopic) -> str:
    """What the model (and the chat text) says about the card."""
    return f"{_TITLES[topic]} · {_place(dashboard)}"
