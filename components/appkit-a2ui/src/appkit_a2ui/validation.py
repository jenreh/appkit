"""Validation of full A2UI message lists, with one readable error for retries."""

import logging
import re
from collections.abc import Iterable, Sequence
from typing import Any
from urllib.parse import urlsplit

from a2ui.core import CatalogApi
from a2ui.core.exceptions import A2uiError
from a2ui.utils import validate_payload

from appkit_a2ui.constants import ALLOWED_URL_SCHEMES, MAX_COMPONENTS, MAX_DEPTH

logger = logging.getLogger(__name__)

_URL_KEYS = frozenset({"url", "src", "href"})
_SCHEME = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*:")


class A2uiSpecError(ValueError):
    """The messages are invalid; the text is written for the model to fix."""


def validate_messages(
    messages: Sequence[dict[str, Any]],
    catalogs: Sequence[CatalogApi],
    *,
    max_components: int = MAX_COMPONENTS,
    max_depth: int = MAX_DEPTH,
) -> list[dict[str, Any]]:
    """Validate ``messages`` against ``catalogs`` and appkit limits.

    Raises:
        A2uiSpecError: with a single readable message.
    """
    ops = [dict(m) for m in messages]
    errors = _limit_errors(ops, max_components, max_depth)
    errors.extend(_url_errors(ops))
    if not errors:
        try:
            validate_payload(list(catalogs), ops)
        except A2uiError as exc:
            errors.append(str(exc))
    if errors:
        raise A2uiSpecError("; ".join(errors))
    return ops


def _components_by_surface(
    ops: Iterable[dict[str, Any]],
) -> dict[str, dict[str, dict[str, Any]]]:
    out: dict[str, dict[str, dict[str, Any]]] = {}
    for op in ops:
        for key in ("createSurface", "updateComponents"):
            body = op.get(key)
            if not isinstance(body, dict):
                continue
            comps = out.setdefault(str(body.get("surfaceId", "")), {})
            for comp in body.get("components") or []:
                if isinstance(comp, dict) and "id" in comp:
                    comps[str(comp["id"])] = comp
    return out


def _limit_errors(ops: list[dict[str, Any]], max_c: int, max_d: int) -> list[str]:
    errors: list[str] = []
    for sid, comps in _components_by_surface(ops).items():
        if len(comps) > max_c:
            errors.append(
                f"Surface '{sid}' has {len(comps)} components; the limit is {max_c}."
            )
        if "root" in comps and (depth := _depth(comps, max_d)) > max_d:
            errors.append(
                f"Surface '{sid}' is {depth} levels deep; the limit is {max_d}."
            )
    return errors


def _child_ids(comp: dict[str, Any]) -> list[str]:
    ids: list[str] = []
    for key in ("child", "children"):
        value = comp.get(key)
        if isinstance(value, str):
            ids.append(value)
        elif isinstance(value, list):
            ids.extend(v for v in value if isinstance(v, str))
        elif isinstance(value, dict) and isinstance(value.get("componentId"), str):
            ids.append(value["componentId"])
    ids.extend(
        tab["child"]
        for tab in comp.get("tabs") or []
        if isinstance(tab, dict) and isinstance(tab.get("child"), str)
    )
    return ids


def _depth(comps: dict[str, dict[str, Any]], max_depth: int) -> int:
    """Depth of the tree below ``root``; stops past the limit (cycle-safe)."""
    best = 0
    stack: list[tuple[str, int]] = [("root", 1)]
    while stack:
        cid, level = stack.pop()
        best = max(best, level)
        if level > max_depth:
            return best
        comp = comps.get(cid)
        if comp is not None:
            stack.extend((child, level + 1) for child in _child_ids(comp))
    return best


def _url_errors(ops: Iterable[dict[str, Any]]) -> list[str]:
    errors: list[str] = []
    for comps in _components_by_surface(ops).values():
        for cid, comp in comps.items():
            errors.extend(
                f"Component '{cid}' uses a disallowed URL '{bad[:60]}'; "
                "only http, https, data and relative URLs are allowed."
                for bad in _bad_urls(comp)
            )
    return errors


def _bad_urls(node: Any, key: str = "") -> Iterable[str]:
    if isinstance(node, str):
        if key in _URL_KEYS and not is_safe_url(node):
            yield node
    elif isinstance(node, dict):
        if node.get("@call") == "openUrl":
            args = node.get("args") or {}
            url = args.get("url") if isinstance(args, dict) else None
            if isinstance(url, str) and not is_safe_url(url, web_only=True):
                yield url
        for k, v in node.items():
            yield from _bad_urls(v, k)
    elif isinstance(node, list):
        for item in node:
            yield from _bad_urls(item, key)


def is_safe_url(url: str, *, web_only: bool = False) -> bool:
    """Allow http(s), ``data:`` and relative URLs (only http(s) if ``web_only``)."""
    value = url.strip()
    if not value:
        return True
    if value.startswith("//"):
        return False
    if not _SCHEME.match(value):
        return not web_only
    scheme = urlsplit(value).scheme.lower()
    allowed = {"http", "https"} if web_only else ALLOWED_URL_SCHEMES
    return scheme in allowed
