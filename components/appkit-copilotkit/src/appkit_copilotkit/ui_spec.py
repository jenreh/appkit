"""Model-written UI specs built into ``mn.*`` components.

A model describes a card as a ``UINode`` tree that names catalog components
(``"card"``, ``"bar_chart"``, ``"map.marker"``) with snake_case props. The
nodes are built with the real factories, so Reflex checks the prop types, and
the result is serialized like any other card. Every problem is a
``UISpecError`` whose message says where it is, so the model can fix it.
"""

import difflib
import functools
import inspect
from typing import Any

import reflex as rx
from pydantic import BaseModel, Field

from appkit_copilotkit.cards import (
    ACTION_ATTR,
    ActionKind,
    CardError,
    card_action,
    card_payload,
)
from appkit_copilotkit.ui_catalog import CatalogEntry, UICatalog, default_catalog

MAX_NODES = 400
MAX_DEPTH = 24
_NODE_KEYS = frozenset({"type", "props", "children", "action"})
_ALWAYS_ALLOWED = frozenset({"style", "key", "id"})


class UISpecError(ValueError):
    """The spec cannot be built; the message names the node and the problem."""


class UIAction(BaseModel):
    """What a button does when clicked."""

    kind: ActionKind = "submit"
    """``submit``: send the values of all named inputs of the card to the
    agent. ``message``: send ``message`` as the user's next chat message."""
    message: str | None = None
    """``message``: the text to send. ``submit``: optional heading."""


class UINode(BaseModel):
    """One component of a UI spec."""

    type: str = Field(description="Catalog component name, e.g. 'card'.")
    props: dict[str, Any] = Field(
        default_factory=dict,
        description=(
            "snake_case props of the component (literal JSON values). A prop "
            "that takes a component (left_section, icon, label) may be a node."
        ),
    )
    children: list["UINode | str"] = Field(
        default_factory=list, description="Child nodes or plain text."
    )
    action: UIAction | None = Field(
        default=None, description="Only on buttons: what a click sends."
    )


@functools.cache
def _signature_params(factory: object) -> frozenset[str]:
    try:
        params = inspect.signature(factory).parameters.values()  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return frozenset()
    keyword_kinds = (
        inspect.Parameter.KEYWORD_ONLY,
        inspect.Parameter.POSITIONAL_OR_KEYWORD,
    )
    return frozenset(p.name for p in params if p.kind in keyword_kinds)


def _allowed_props(entry: CatalogEntry) -> frozenset[str]:
    return (
        frozenset(entry.component.get_props())
        | _signature_params(entry.factory)
        | _ALWAYS_ALLOWED
    )


def _suggest(word: str, options: list[str] | frozenset[str]) -> str:
    close = difflib.get_close_matches(word, list(options), n=3)
    return f"; did you mean {', '.join(close)}?" if close else ""


class _Builder:
    def __init__(self, catalog: UICatalog) -> None:
        self.catalog = catalog
        self.count = 0

    def is_node(self, value: object) -> bool:
        # A dict is a node when it has a node's keys only and names a
        # catalog component or carries props/children (then a bad name is
        # reported instead of passing the dict on as a plain value).
        return (
            isinstance(value, dict)
            and isinstance(value.get("type"), str)
            and set(value) <= _NODE_KEYS
            and (value["type"] in self.catalog or len(value) > 1)
        )

    def prop_value(self, value: Any, path: str, depth: int) -> Any:
        if isinstance(value, UINode):
            return self.build(value, path, depth + 1)
        if self.is_node(value):
            return self.build(UINode.model_validate(value), path, depth + 1)
        if isinstance(value, list):
            return [
                self.prop_value(v, f"{path}[{i}]", depth) for i, v in enumerate(value)
            ]
        return value

    def props(
        self, node: UINode, entry: CatalogEntry, path: str, depth: int
    ) -> dict[str, Any]:
        allowed = _allowed_props(entry)
        props: dict[str, Any] = {}
        for key, value in node.props.items():
            if key.startswith("on_"):
                msg = (
                    f"{path} ({node.type}): event props like '{key}' are not "
                    "allowed; use 'action' on a button"
                )
                raise UISpecError(msg)
            if key == "name" and key not in allowed:
                # Inputs like slider or rating declare no name; the browser
                # still needs one to collect the value.
                props.setdefault("custom_attrs", {})["name"] = value
                continue
            if key not in allowed:
                hint = _suggest(key, allowed)
                msg = f"{path} ({node.type}): unknown prop '{key}'{hint}"
                raise UISpecError(msg)
            props[key] = self.prop_value(value, f"{path}.props.{key}", depth)
        return props

    def build(self, node: UINode, path: str = "root", depth: int = 0) -> rx.Component:
        self.count += 1
        if self.count > MAX_NODES or depth > MAX_DEPTH:
            msg = (
                f"{path}: the spec is too large "
                f"(at most {MAX_NODES} nodes, depth {MAX_DEPTH})"
            )
            raise UISpecError(msg)
        entry = self.catalog.get(node.type)
        if entry is None:
            hint = _suggest(node.type, self.catalog.names())
            msg = f"{path}: unknown component '{node.type}'{hint}"
            raise UISpecError(msg)
        props = self.props(node, entry, path, depth)
        children = [
            child
            if isinstance(child, str)
            else self.build(child, f"{path}.children[{i}]", depth + 1)
            for i, child in enumerate(node.children)
        ]
        if node.action is not None:
            props["custom_attrs"] = {
                **props.get("custom_attrs", {}),
                **_action_attrs(node.action, path),
            }
        try:
            return entry.factory(*children, **props)
        except UISpecError:
            raise
        except Exception as exc:  # Reflex raises many types for bad props
            msg = f"{path} ({node.type}): {exc}"
            raise UISpecError(msg) from exc


def _action_attrs(action: UIAction, path: str) -> dict[str, str]:
    try:
        return card_action(action.kind, action.message)
    except CardError as exc:
        msg = f"{path}.action: {exc}"
        raise UISpecError(msg) from exc


def build_component(
    node: UINode | dict[str, Any], catalog: UICatalog | None = None
) -> rx.Component:
    """Build the ``mn.*`` component tree a spec describes."""
    spec = node if isinstance(node, UINode) else UINode.model_validate(node)
    return _Builder(catalog if catalog is not None else default_catalog()).build(spec)


def render_ui_card(
    node: UINode | dict[str, Any], summary: str = "", catalog: UICatalog | None = None
) -> dict[str, Any]:
    """The card payload of a spec (``card_payload`` of the built tree)."""
    catalog = catalog if catalog is not None else default_catalog()
    component = build_component(node, catalog)
    try:
        return card_payload(component, summary, catalog.library_keys())
    except CardError as exc:
        raise UISpecError(str(exc)) from exc


__all__ = [
    "ACTION_ATTR",
    "MAX_NODES",
    "UIAction",
    "UINode",
    "UISpecError",
    "build_component",
    "render_ui_card",
]
