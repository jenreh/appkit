"""Reflex wrapper for ``AppkitA2uiSurface`` (A2UI messages -> Mantine UI).

The JSX asset holds the catalog renderers. The catalog JSON itself comes from
Python (``a2ui_catalog_var``), so schema and renderers cannot drift apart.
"""

import json
from typing import Any

import reflex as rx
from reflex.components.component import NoSSRComponent
from reflex.vars.base import Var

from appkit_a2ui.catalogs import mantine_catalog_json
from appkit_mantine.charts import MANTINE_CHARTS_LIBRARY, RECHARTS_LIBRARY
from appkit_mantine.maps_base import MAPS_LIBRARY

_JSX = rx.asset("a2ui_mantine.jsx", shared=True)
# importable_path omits the ?v= content hash (see appkit_mantine.maps_base).
A2UI_LIBRARY = _JSX.importable_path

A2UI_LIB_DEPENDENCIES: list[str] = [
    "@copilotkit/a2ui-renderer@1.91.0",
    "@a2ui/web_core@^0.15.0",
    MANTINE_CHARTS_LIBRARY,
    RECHARTS_LIBRARY,
    "lucide-react",
    "zod@^4.0.0",
]


def _import_expr(path: str) -> Var:
    return Var(_js_expr=f"(() => import({json.dumps(path)}))", _var_type=Any)


def a2ui_loader_var() -> Var:
    """JS ``() => import(<a2ui_mantine.jsx>)`` (loaded lazily by the provider)."""
    return _import_expr(A2UI_LIBRARY)


def a2ui_maps_loader_var() -> Var:
    """JS ``() => import(<maps.jsx>)``: the MapLibre module of appkit_mantine."""
    return _import_expr(MAPS_LIBRARY)


def a2ui_catalog_var() -> Var:
    """The appkit Mantine catalog JSON as a JS object literal."""
    return Var(_js_expr=json.dumps(mantine_catalog_json()), _var_type=dict[str, Any])


class A2uiSurface(NoSSRComponent):
    """Renders one A2UI surface from its message array (JSON string)."""

    library = A2UI_LIBRARY
    lib_dependencies: list[str] = A2UI_LIB_DEPENDENCIES
    tag = "AppkitA2uiSurface"

    messages: Var[str]
    surface_id: Var[str]
    action_url: Var[str]
    catalog_json: Var[dict[str, Any]]
    load_maps: Var[Any]


def a2ui_surface(
    messages: str | Var[str],
    surface_id: str | Var[str],
    *,
    action_url: str | Var[str] = "",
    **props: Any,
) -> rx.Component:
    """A2UI surface; user actions POST to ``action_url`` and apply the reply."""
    return A2uiSurface.create(
        messages=messages,
        surface_id=surface_id,
        action_url=action_url,
        catalog_json=a2ui_catalog_var(),
        load_maps=a2ui_maps_loader_var(),
        **props,
    )
