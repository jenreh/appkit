"""Sales data for the CopilotKit dashboard example.

A small synthetic dataset (deterministic, no database) of monthly revenue per
region. ``build_dashboard`` turns a region and a year into the complete
dashboard the agent sends to the page: KPIs, a monthly series against the
previous year, a product split and a region ranking.
"""

import logging
import math
from typing import Literal

from pydantic import BaseModel

logger = logging.getLogger(__name__)

ALL_REGIONS = "All regions"
FIRST_YEAR = 2020
LAST_YEAR = 2026
DEFAULT_YEAR = LAST_YEAR
CHART_TYPES = ("area", "bar", "line")
MONTHS = (
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
)  # fmt: skip
_SEASON = (0.86, 0.9, 1.0, 0.97, 1.0, 1.04, 0.92, 0.88, 1.03, 1.08, 1.12, 1.2)
_BASE_YEAR = 2024

# name: monthly revenue in k€ (base year), yearly growth, average order in €,
# color, other spellings
_REGIONS: dict[str, tuple[float, float, float, str, tuple[str, ...]]] = {
    "Europe": (420.0, 0.08, 2400.0, "blue.6", ("europa", "emea")),
    "North America": (510.0, 0.11, 3100.0, "teal.6", ("nordamerika", "usa")),
    "Asia Pacific": (360.0, 0.18, 1900.0, "grape.6", ("asia", "asien", "apac")),
    "Latin America": (140.0, 0.05, 1500.0, "orange.6", ("lateinamerika", "latam")),
}
_ALL_ALIASES = ("all", "alle", "global", "world", "total", "gesamt", "overall")
_PRODUCTS = (
    ("Cloud", 0.42, "indigo.6"),
    ("Licenses", 0.26, "cyan.6"),
    ("Services", 0.2, "teal.6"),
    ("Support", 0.12, "yellow.6"),
)
REGION_NAMES = (ALL_REGIONS, *_REGIONS)

ChartType = Literal["area", "bar", "line"]


class Kpi(BaseModel):
    label: str
    value: str
    delta_pct: float | None = None


class MonthPoint(BaseModel):
    month: str
    revenue: float
    previous: float


class Share(BaseModel):
    name: str
    value: float
    color: str


class DashboardState(BaseModel):
    """Shared state between the dashboard agent and the page."""

    region: str = ""
    year: int = 0
    chart_type: ChartType = "area"
    kpis: list[Kpi] = []
    monthly: list[MonthPoint] = []
    products: list[Share] = []
    regions: list[Share] = []


def find_region(name: str) -> str | None:
    """Canonical region name for a name or alias, ``None`` if unknown."""
    key = name.strip().lower()
    if key in _ALL_ALIASES or key == ALL_REGIONS.lower():
        return ALL_REGIONS
    for region, (*_, aliases) in _REGIONS.items():
        if key == region.lower() or key in aliases:
            return region
    return None


def region_in_text(text: str) -> str | None:
    """First region named anywhere in a lower-cased text."""
    for region, (*_, aliases) in _REGIONS.items():
        for name in (region.lower(), *aliases):
            if f" {name} " in f" {text} ":
                return region
    if any(f" {alias} " in f" {text} " for alias in _ALL_ALIASES):
        return ALL_REGIONS
    return None


def _month_revenue(region: str, year: int, month: int) -> float:
    base, growth, *_ = _REGIONS[region]
    trend = base * (1 + growth) ** (year - _BASE_YEAR)
    wobble = 1 + 0.05 * math.sin(month * 1.7 + len(region) + year)
    return trend * _SEASON[month] * wobble


def _monthly(region: str, year: int) -> list[float]:
    regions = list(_REGIONS) if region == ALL_REGIONS else [region]
    return [
        round(sum(_month_revenue(name, year, month) for name in regions), 1)
        for month in range(len(MONTHS))
    ]


def _orders(region: str, revenue_k: float) -> int:
    if region == ALL_REGIONS:
        average = sum(r[2] for r in _REGIONS.values()) / len(_REGIONS)
    else:
        average = _REGIONS[region][2]
    return round(revenue_k * 1000 / average)


def format_money(value_k: float) -> str:
    """Revenue in k€ as a short label: ``€5.6M`` or ``€840k``."""
    if value_k >= 1000:  # noqa: PLR2004
        return f"€{value_k / 1000:.1f}M"
    return f"€{value_k:.0f}k"


def _delta(current: float, previous: float) -> float:
    return round((current - previous) / previous * 100, 1)


def build_dashboard(
    region: str, year: int, chart_type: ChartType = "area"
) -> DashboardState:
    """The full dashboard for a canonical region name and a year."""
    current = _monthly(region, year)
    previous = _monthly(region, year - 1)
    revenue, revenue_before = sum(current), sum(previous)
    orders, orders_before = _orders(region, revenue), _orders(region, revenue_before)
    best = max(range(len(MONTHS)), key=current.__getitem__)
    kpis = [
        Kpi(
            label="Revenue",
            value=format_money(revenue),
            delta_pct=_delta(revenue, revenue_before),
        ),
        Kpi(
            label="Orders",
            value=f"{orders:,}",
            delta_pct=_delta(orders, orders_before),
        ),
        Kpi(label="Avg. order", value=f"€{revenue * 1000 / orders:,.0f}"),
        Kpi(
            label="Best month", value=f"{MONTHS[best]} ({format_money(current[best])})"
        ),
    ]
    regions = sorted(
        (
            Share(name=name, value=round(sum(_monthly(name, year))), color=color)
            for name, (*_, color, _aliases) in _REGIONS.items()
        ),
        key=lambda share: share.value,
        reverse=True,
    )
    return DashboardState(
        region=region,
        year=year,
        chart_type=chart_type,
        kpis=kpis,
        monthly=[
            MonthPoint(month=month, revenue=now, previous=before)
            for month, now, before in zip(MONTHS, current, previous, strict=True)
        ],
        products=[
            Share(name=name, value=round(revenue * share), color=color)
            for name, share, color in _PRODUCTS
        ],
        regions=regions,
    )


def describe(dashboard: DashboardState) -> str:
    """One-paragraph summary of a dashboard, for the chat."""
    if not dashboard.kpis:
        return "There is no dashboard yet."
    revenue, orders, average, best = dashboard.kpis
    top = max(dashboard.products, key=lambda share: share.value)
    total = sum(share.value for share in dashboard.products) or 1
    return (
        f"{dashboard.region} {dashboard.year}: revenue {revenue.value} "
        f"({revenue.delta_pct:+.1f}% vs {dashboard.year - 1}), {orders.value} "
        f"orders ({orders.delta_pct:+.1f}%), average order {average.value}. "
        f"Best month: {best.value}. Top product: {top.name} "
        f"({top.value / total:.0%} of revenue)."
    )


def unknown_region_message(name: str) -> str:
    return f"I don't know the region {name}. Try one of: {', '.join(REGION_NAMES)}."


def year_error(year: int) -> str | None:
    if FIRST_YEAR <= year <= LAST_YEAR:
        return None
    return f"I only have data from {FIRST_YEAR} to {LAST_YEAR}."
