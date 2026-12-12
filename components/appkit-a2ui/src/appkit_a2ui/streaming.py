"""Incremental compiler: stream A2UI Express (or Direct JSON) into surface ops.

Wraps the SDK's ``Parser.open_stream()``. The SDK emits Express only once
``root`` is defined, then each component as it completes (string props grow
progressively), so the model should write ``root`` first.  This module merges
the emitted messages into per-surface state and renders it as a *valid*
operation list at any moment, which is what a replacing ``ACTIVITY_SNAPSHOT``
needs.  Pure Python, no I/O.
"""

import copy
import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from a2ui.core import CatalogApi
from a2ui.core.exceptions import A2uiError
from a2ui.inference_formats import DirectJsonFormat, ExpressFormat
from a2ui.parser import A2uiPart, to_message_dicts

from appkit_a2ui.constants import A2UI_VERSION
from appkit_a2ui.validation import A2uiSpecError, validate_messages

logger = logging.getLogger(__name__)

SpecFormat = Literal["express", "json"]
_TAGS = re.compile(r"</?a2ui(?:-json)?>")
_FENCE = re.compile(r"^\s*```[a-zA-Z0-9_-]*\s*\n|\n\s*```\s*$")


def normalize_spec(spec: str) -> str:
    """Strip sentinel tags / code fences models add around a spec."""
    return _FENCE.sub("", _TAGS.sub("", spec))


def detect_format(spec: str, default: SpecFormat = "express") -> SpecFormat:
    """JSON arrays are Direct JSON, anything else is Express (or ``default``)."""
    head = normalize_spec(spec).lstrip()[:1]
    if head in {"[", "{"}:
        return "json"
    return default


def apply_data_update(
    ops: list[dict[str, Any]], surface_id: str, path: str, value: Any
) -> list[dict[str, Any]]:
    """Fold ``value`` at ``path`` into the surface's root data-model op (a copy)."""
    out = copy.deepcopy(ops)
    for op in out:
        body = op.get("updateDataModel")
        if body and body.get("surfaceId") == surface_id and body.get("path") == "/":
            data = body.get("value")
            break
    else:
        body = {"surfaceId": surface_id, "path": "/", "value": {}}
        out.append({"version": A2UI_VERSION, "updateDataModel": body})
        data = body["value"]
    if path in {"", "/"}:
        body["value"] = copy.deepcopy(value)
    else:
        if not isinstance(data, dict):
            data = {}
            body["value"] = data
        set_pointer(data, path, copy.deepcopy(value))
    return out


@dataclass
class StreamDelta:
    """What a ``feed`` call changed."""

    changed: bool = False
    new_component_ids: list[str] = field(default_factory=list)
    data_changed: bool = False


@dataclass
class _Surface:
    surface_id: str
    catalog_id: str | None = None
    components: dict[str, dict[str, Any]] = field(default_factory=dict)
    data: Any = field(default_factory=dict)
    has_data: bool = False
    deleted: bool = False


class SurfaceStream:
    """Feed spec text deltas; read ``snapshot()`` at any time."""

    def __init__(
        self,
        surface_id: str,
        catalogs: Sequence[CatalogApi],
        *,
        catalog_id: str | None = None,
        fmt: SpecFormat = "express",
    ) -> None:
        self.surface_id = surface_id
        self.catalogs = list(catalogs)
        self.catalog_id = catalog_id or self.catalogs[0].id
        self.fmt = fmt
        self.error: str | None = None
        self._surfaces: dict[str, _Surface] = {}
        self._closed = False
        self._buffer_len = 0
        if fmt == "express":
            fmt_obj = ExpressFormat(
                self.catalogs, surface_id=surface_id, version=A2UI_VERSION
            )
        else:
            fmt_obj = DirectJsonFormat(self.catalogs)
        self._stream = fmt_obj.create_parser().open_stream(wrapped=False)

    # -- feeding -----------------------------------------------------------------

    def feed(self, delta: str) -> StreamDelta:
        """Feed more spec text; returns what changed. Errors end the stream."""
        result = StreamDelta()
        if self.error or self._closed or not delta:
            return result
        try:
            parts = self._stream.feed(delta)
        except A2uiError as exc:
            self.error = str(exc)
            parts = getattr(exc, "partial_results", None) or []
            logger.debug("A2UI stream ended mid-spec: %s", exc)
        for part in parts:
            if isinstance(part, A2uiPart):
                self._merge(to_message_dicts(part.a2ui), result)
        return result

    def close(self) -> list[dict[str, Any]]:
        """Finish the spec and return the validated final operations.

        Raises:
            A2uiSpecError: if the stream broke or the result is invalid.
        """
        if not self._closed:
            self._closed = True
            if not self.error:
                try:
                    parts = self._stream.close()
                except A2uiError as exc:
                    self.error = str(exc)
                    parts = getattr(exc, "partial_results", None) or []
                for part in parts:
                    if isinstance(part, A2uiPart):
                        self._merge(to_message_dicts(part.a2ui), StreamDelta())
        if self.error:
            raise A2uiSpecError(self.error)
        ops = self.snapshot()
        if not ops:
            msg = "The spec produced no surface; define `root = ...` first."
            raise A2uiSpecError(msg)
        return validate_messages(ops, self.catalogs)

    # -- state -------------------------------------------------------------------

    def snapshot(self) -> list[dict[str, Any]]:
        """Current valid operations for every live surface (deep copies)."""
        ops: list[dict[str, Any]] = []
        for s in self._surfaces.values():
            if s.deleted or "root" not in s.components:
                continue
            create: dict[str, Any] = {"surfaceId": s.surface_id}
            create["catalogId"] = s.catalog_id or self.catalog_id
            ops.append({"version": A2UI_VERSION, "createSurface": create})
            ops.append(
                {
                    "version": A2UI_VERSION,
                    "updateComponents": {
                        "surfaceId": s.surface_id,
                        "components": copy.deepcopy(list(s.components.values())),
                    },
                }
            )
            if s.has_data:
                ops.append(
                    {
                        "version": A2UI_VERSION,
                        "updateDataModel": {
                            "surfaceId": s.surface_id,
                            "path": "/",
                            "value": copy.deepcopy(s.data),
                        },
                    }
                )
        return ops

    @property
    def component_count(self) -> int:
        return sum(len(s.components) for s in self._surfaces.values())

    def _surface(self, surface_id: str) -> _Surface:
        return self._surfaces.setdefault(surface_id, _Surface(surface_id))

    def _merge(self, messages: list[dict[str, Any]], out: StreamDelta) -> None:
        for msg in messages:
            if body := msg.get("createSurface"):
                surf = self._surface(body["surfaceId"])
                surf.deleted = False
                surf.catalog_id = body.get("catalogId", surf.catalog_id)
                self._set_components(surf, body.get("components"), out)
                if "dataModel" in body:
                    surf.data = copy.deepcopy(body["dataModel"])
                    surf.has_data = True
                    out.data_changed = out.changed = True
            elif body := msg.get("updateComponents"):
                self._set_components(
                    self._surface(body["surfaceId"]), body.get("components"), out
                )
            elif body := msg.get("updateDataModel"):
                self._set_data(self._surface(body["surfaceId"]), body, out)
            elif body := msg.get("deleteSurface"):
                self._surface(body["surfaceId"]).deleted = True
                out.changed = True

    @staticmethod
    def _set_components(
        surf: _Surface, components: list[dict[str, Any]] | None, out: StreamDelta
    ) -> None:
        for comp in components or []:
            cid = str(comp["id"])
            if cid not in surf.components:
                out.new_component_ids.append(cid)
            surf.components[cid] = comp
            out.changed = True

    @staticmethod
    def _set_data(surf: _Surface, body: dict[str, Any], out: StreamDelta) -> None:
        path = body.get("path") or "/"
        if path == "/":
            surf.data = copy.deepcopy(body.get("value"))
        else:
            if not isinstance(surf.data, dict):
                surf.data = {}
            set_pointer(
                surf.data, path, copy.deepcopy(body.get("value")), "value" in body
            )
        surf.has_data = True
        out.data_changed = out.changed = True


def set_pointer(
    root: dict[str, Any], path: str, value: Any, present: bool = True
) -> None:
    """Set (or delete, if ``present`` is false) ``path`` in ``root`` (JSON pointer)."""
    tokens = [t.replace("~1", "/").replace("~0", "~") for t in path.split("/")[1:]]
    node: Any = root
    for token in tokens[:-1]:
        if isinstance(node, list):
            node = node[int(token)]
            continue
        nxt = node.get(token)
        if not isinstance(nxt, dict | list):
            nxt = {}
            node[token] = nxt
        node = nxt
    last = tokens[-1]
    if isinstance(node, list):
        index = len(node) if last == "-" else int(last)
        if present:
            node.insert(index, value) if index >= len(node) else node.__setitem__(
                index, value
            )
        else:
            del node[index]
    elif present:
        node[last] = value
    else:
        node.pop(last, None)


def compile_spec(
    spec: str,
    surface_id: str,
    catalogs: Sequence[CatalogApi],
    *,
    catalog_id: str | None = None,
    fmt: SpecFormat = "express",
) -> list[dict[str, Any]]:
    """Compile and validate a whole spec; raises ``A2uiSpecError``."""
    stream = SurfaceStream(surface_id, catalogs, catalog_id=catalog_id, fmt=fmt)
    stream.feed(normalize_spec(spec))
    return stream.close()
