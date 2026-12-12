"""pydantic-ai tools that let a model render A2UI surfaces.

``a2ui_toolset()`` gives an agent:

- ``render_a2ui(surface_id, catalog_id, spec)``: compile an A2UI Express (or
  JSON) spec, validate it and show the surface. An invalid spec raises
  ``ModelRetry`` with the exact problem. While the model is still writing the
  ``spec`` argument, ``A2uiStreamTransformer`` streams the surface progressively;
  the snapshot returned here replaces the streamed one.
- ``update_a2ui_data(surface_id, path, value)``: change data of a surface.
- ``delete_a2ui_surface(surface_id)``: remove a surface.

The operations travel as AG-UI ``ACTIVITY_SNAPSHOT`` events in the tool's
``ToolReturn.metadata``, never in the model-facing return value.
"""

import logging
from collections.abc import Sequence
from typing import Any

from pydantic_ai import FunctionToolset, ModelRetry, RunContext
from pydantic_ai.messages import ToolReturn

from appkit_a2ui.catalogs import DEFAULT_CATALOG_IDS, UnknownCatalogError, get_catalog
from appkit_a2ui.constants import A2UI_VERSION
from appkit_a2ui.prompts import build_a2ui_prompt
from appkit_a2ui.streaming import (
    SpecFormat,
    apply_data_update,
    compile_spec,
    detect_format,
)
from appkit_a2ui.validation import A2uiSpecError
from appkit_copilotkit.a2ui_surfaces import (
    DELETE_TOOL,
    RENDER_TOOL,
    STATUS_RENDERED,
    STATUS_UPDATED,
    UPDATE_TOOL,
    message_id_for,
    replay_surfaces,
    surface_snapshot,
)

logger = logging.getLogger(__name__)


def a2ui_toolset(
    catalog_ids: Sequence[str] | None = None,
    *,
    fmt: SpecFormat = "express",
    max_retries: int = 3,
) -> FunctionToolset[Any]:
    """Tools (and their instructions) to render A2UI surfaces."""
    ids = tuple(catalog_ids) if catalog_ids else DEFAULT_CATALOG_IDS

    def render_a2ui(
        ctx: RunContext[Any], surface_id: str, catalog_id: str, spec: str
    ) -> ToolReturn:
        """Show an A2UI surface (dashboard, form, map, ...) in the chat.

        Args:
            surface_id: Short id of the surface; reusing an id replaces it.
            catalog_id: One of the catalog ids from the instructions.
            spec: The surface as A2UI Express text, `root = ...` first.
        """
        if catalog_id not in ids:
            msg = f"Unknown catalog_id. Use one of: {', '.join(ids)}"
            raise ModelRetry(msg)
        try:
            catalog = get_catalog(catalog_id)
            ops = compile_spec(
                spec,
                surface_id,
                [catalog],
                catalog_id=catalog_id,
                fmt=detect_format(spec, fmt),
            )
        except (A2uiSpecError, UnknownCatalogError) as exc:
            logger.debug("render_a2ui spec rejected: %s", exc)
            raise ModelRetry(f"The spec is invalid: {exc}") from exc
        logger.debug("render_a2ui surface=%s ops=%d", surface_id, len(ops))
        return ToolReturn(
            return_value={"status": STATUS_RENDERED, "surfaceId": surface_id},
            metadata=[surface_snapshot(message_id_for(ctx.tool_call_id), ops)],
        )

    def update_a2ui_data(
        ctx: RunContext[Any], surface_id: str, path: str, value: Any
    ) -> ToolReturn:
        """Change data of an existing surface without redrawing it.

        Args:
            surface_id: Id of a surface you rendered.
            path: JSON pointer into the data model, e.g. "/selected" or "/".
            value: The new JSON value at `path`.
        """
        record = replay_surfaces(ctx.messages, default_format=fmt).get(surface_id)
        if record is None:
            msg = f"No surface '{surface_id}' to update. Render it first."
            raise ModelRetry(msg)
        ops = apply_data_update(record.ops, surface_id, path, value)
        return ToolReturn(
            return_value={"status": STATUS_UPDATED, "surfaceId": surface_id},
            metadata=[surface_snapshot(record.message_id, ops)],
        )

    def delete_a2ui_surface(ctx: RunContext[Any], surface_id: str) -> ToolReturn:
        """Remove a surface from the chat.

        Args:
            surface_id: Id of a surface you rendered.
        """
        record = replay_surfaces(ctx.messages, default_format=fmt).get(surface_id)
        if record is None:
            msg = f"No surface '{surface_id}' to delete."
            raise ModelRetry(msg)
        delete = {"version": A2UI_VERSION, "deleteSurface": {"surfaceId": surface_id}}
        return ToolReturn(
            return_value={"status": STATUS_UPDATED, "surfaceId": surface_id},
            metadata=[surface_snapshot(record.message_id, [delete])],
        )

    toolset: FunctionToolset[Any] = FunctionToolset(
        max_retries=max_retries,
        instructions=build_a2ui_prompt(ids, fmt=fmt),
    )
    toolset.add_function(render_a2ui, name=RENDER_TOOL)
    toolset.add_function(update_a2ui_data, name=UPDATE_TOOL)
    toolset.add_function(delete_a2ui_surface, name=DELETE_TOOL)
    return toolset
