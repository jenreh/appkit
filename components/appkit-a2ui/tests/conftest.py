"""Shared fixtures for appkit-a2ui tests."""

from typing import Any

import pytest

from appkit_a2ui.catalogs import get_catalog
from appkit_a2ui.constants import APPKIT_MANTINE_CATALOG_ID, BASIC_CATALOG_ID

DASHBOARD_SPEC = """\
root = Stack([title, kpis, chart, table])
title = Title("Q3 sales", 2)
kpis = SimpleGrid([k1, k2], 2)
k1 = Stat("Revenue", "$4.2M", "+12%", "up")
k2 = Stat("Orders", "1,204", "-3%", "down")
$/sales = [{region: "EMEA", rev: 120}, {region: "APAC", rev: 90}]
chart = BarChart($/sales, "region", [{name: "rev", label: "Revenue"}])
table = Table([{key: "region", label: "Region"}, {key: "rev", label: "Rev"}], $/sales)
"""


@pytest.fixture(scope="session")
def mantine() -> Any:
    return get_catalog(APPKIT_MANTINE_CATALOG_ID)


@pytest.fixture(scope="session")
def basic() -> Any:
    return get_catalog(BASIC_CATALOG_ID)


@pytest.fixture
def dashboard_spec() -> str:
    return DASHBOARD_SPEC
