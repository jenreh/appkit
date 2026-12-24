"""Page state of the sales dashboard demo."""

import logging
from typing import Any

import reflex as rx
from pydantic import ValidationError

from appkit_copilotkit_demo.sales_dashboard.data import (
    ALL_REGIONS,
    CHART_TYPES,
    DEFAULT_YEAR,
    FIRST_YEAR,
    LAST_YEAR,
    DashboardState,
    build_dashboard,
    find_region,
)
from appkit_copilotkit_demo.shared.run_status import RunStatusMixin

logger = logging.getLogger(__name__)


class DashboardPageState(RunStatusMixin, rx.State):
    region: str = ""
    year: int = 0
    chart_type: str = "area"
    kpis: list[dict[str, Any]] = []
    monthly: list[dict[str, Any]] = []
    products: list[dict[str, Any]] = []
    regions: list[dict[str, Any]] = []

    @rx.var
    def agent_state(self) -> dict[str, Any]:
        return self._dashboard().model_dump(mode="json")

    @rx.var
    def has_dashboard(self) -> bool:
        return len(self.kpis) > 0

    @rx.var
    def title(self) -> str:
        return f"{self.region} {self.year}" if self.kpis else "Sales dashboard"

    @rx.var
    def year_label(self) -> str:
        return str(self.year) if self.year else ""

    @rx.var
    def kpi_cards(self) -> list[dict[str, str]]:
        cards = []
        for kpi in self.kpis:
            delta = kpi.get("delta_pct")
            cards.append(
                {
                    "label": str(kpi.get("label", "")),
                    "value": str(kpi.get("value", "")),
                    "delta": "" if delta is None else f"{delta:+.1f}%",
                    "color": "teal" if (delta or 0) >= 0 else "red",
                    "compare": f"vs {self.year - 1}",
                }
            )
        return cards

    @rx.var
    def series(self) -> list[dict[str, str]]:
        return [
            {"name": "revenue", "label": self.year_label, "color": "blue.6"},
            {"name": "previous", "label": str(self.year - 1), "color": "gray.5"},
        ]

    def _dashboard(self) -> DashboardState:
        return DashboardState.model_validate(
            {
                "region": self.region,
                "year": self.year,
                "chart_type": self.chart_type,
                "kpis": self.kpis,
                "monthly": self.monthly,
                "products": self.products,
                "regions": self.regions,
            }
        )

    def _apply(self, dashboard: DashboardState) -> None:
        data = dashboard.model_dump(mode="json")
        self.region = data["region"]
        self.year = data["year"]
        self.chart_type = data["chart_type"]
        self.kpis = data["kpis"]
        self.monthly = data["monthly"]
        self.products = data["products"]
        self.regions = data["regions"]

    @rx.event
    def handle_state_change(self, state: dict[str, Any]) -> None:
        try:
            dashboard = DashboardState.model_validate(state)
        except ValidationError:
            logger.warning("Ignoring invalid dashboard state from the agent")
            return
        self._apply(dashboard)

    @rx.event
    def select_region(self, value: str) -> None:
        region = find_region(value)
        if region is not None:
            self._apply(
                build_dashboard(region, self.year or DEFAULT_YEAR, self._chart())
            )

    @rx.event
    def select_year(self, value: str) -> None:
        if value.isdigit() and FIRST_YEAR <= int(value) <= LAST_YEAR:
            region = self.region or ALL_REGIONS
            self._apply(build_dashboard(region, int(value), self._chart()))

    @rx.event
    def select_chart_type(self, value: str) -> None:
        if value in CHART_TYPES:
            self.chart_type = value

    def _chart(self) -> Any:
        return self.chart_type if self.chart_type in CHART_TYPES else "area"

    @rx.event
    def handle_card_rendered(self, call: dict[str, Any]) -> None:
        if call.get("status") == "complete":
            self._log(f"{call.get('name')}: card sent to the chat")
