"""Chat cards built from ``mn.*`` components and sent as JSON data.

An agent tool builds a card with ``mn.*`` (and ``rx.icon`` / plain ``rx.el``)
components, turns it into data with ``card_payload`` and returns it, or a
model writes a ``UINode`` spec that ``appkit_copilotkit.ui_spec`` builds into
the same components. ``ck.card_renderers`` draws the Mantine components in the
chat message. The card is part of the tool result, so it stays in the chat
history.

Cards are data, not live components: every prop must be a literal value
(no state vars, no ``rx.cond``/``rx.foreach``) and there are no event
handlers. Instead, inputs with a ``name`` are collected by the browser and
buttons carry a ``card_action`` that sends the values (or a fixed message) to
the agent as the user's next message.
"""

import json
from collections.abc import Collection
from typing import Any, Literal

import reflex as rx
from reflex.vars.base import LiteralVar, Var
from reflex_components_core.base.bare import Bare

CARD_MARKER = "appkit_card"
CARD_VERSION = 1
ACTION_ATTR = "data-appkit-action"
LOCAL_ASSET_PREFIX = "$/public/external/"

HTML_TAGS = frozenset(
    {
        "div", "span", "p", "strong", "em", "b", "i", "u", "small", "br", "hr",
        "ul", "ol", "li", "code", "pre", "blockquote", "h1", "h2", "h3", "h4",
        "h5", "h6", "table", "thead", "tbody", "tr", "th", "td", "a", "img",
    }
)  # fmt: skip

ActionKind = Literal["submit", "message"]


class CardError(ValueError):
    """The component cannot be sent as a card."""


def library_key(library: str) -> str:
    """Stable renderer key of a JS library.

    ``@mantine/core@9.7.3`` -> ``@mantine/core``; a shared asset such as
    ``$/public/external/appkit_mantine/maps_base/maps.jsx`` ->
    ``appkit_mantine/maps_base/maps.jsx``.
    """
    if library.startswith(LOCAL_ASSET_PREFIX):
        return library.removeprefix(LOCAL_ASSET_PREFIX)
    name, sep, _version = library.rpartition("@")
    return name if sep and name else library


def card_action(
    kind: ActionKind = "submit", message: str | None = None
) -> dict[str, str]:
    """``custom_attrs`` that make a button send something to the agent.

    ``submit`` sends the values of every named input of the card (``message``
    is the heading of that chat message); ``message`` sends ``message`` as is.
    Use as ``mn.button("Book", custom_attrs=card_action("submit"))``.
    """
    if kind == "message" and not message:
        msg = "a 'message' action needs the message text"
        raise CardError(msg)
    action: dict[str, str] = {"kind": kind}
    if message:
        action["message"] = message
    return {ACTION_ATTR: json.dumps(action)}


def _allowed_libraries() -> frozenset[str]:
    from appkit_copilotkit.ui_catalog import default_catalog  # noqa: PLC0415

    return default_catalog().library_keys()


def _library_key(component: rx.Component, allowed: Collection[str]) -> str:
    library = getattr(component, "library", None)
    tag = component.tag or ""
    if library is None:
        if tag in HTML_TAGS:
            return "html"
        msg = f"<{tag}> is not an allowed HTML element in a card"
        raise CardError(msg)
    key = library_key(library)
    if key not in allowed:
        msg = (
            f"{type(component).__name__} comes from {library}; cards support "
            "the libraries of the mn.* components, lucide icons and plain HTML"
        )
        raise CardError(msg)
    return key


def _value(value: Any, where: str, allowed: Collection[str]) -> Any:
    """A JSON value for a prop; nested components become nodes."""
    if isinstance(value, rx.Component):
        return _tree(value, allowed)
    if isinstance(value, LiteralVar):
        return _value(value._var_value, where, allowed)  # noqa: SLF001
    if isinstance(value, Var):
        msg = f"{where} is not a literal value ({value}); cards cannot use state"
        raise CardError(msg)
    if isinstance(value, dict):
        return {str(k): _value(v, where, allowed) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_value(v, where, allowed) for v in value]
    return value


def _tree(component: rx.Component, allowed: Collection[str]) -> dict[str, Any] | str:
    if isinstance(component, Bare):
        contents = _value(component.contents, "text", allowed)
        if isinstance(contents, dict):
            return contents
        return "" if contents is None else str(contents)
    name = type(component).__name__
    if component.event_triggers:
        events = ", ".join(sorted(component.event_triggers))
        msg = f"{name} has event handlers ({events}); cards cannot run events"
        raise CardError(msg)
    library = _library_key(component, allowed)
    props = {
        key: _value(var, f"{name}.{key}", allowed)
        for key, var in component._render().props.items()  # noqa: SLF001
    }
    node: dict[str, Any] = {
        "$tag": component.tag,
        "$lib": library,
        "props": props,
        "children": [_tree(child, allowed) for child in component.children],
    }
    if isinstance(props.get("name"), str) and "on_change" in (
        type(component).get_event_triggers()
    ):
        node["$input"] = True
    return node


def component_tree(
    component: rx.Component, libraries: Collection[str] | None = None
) -> dict[str, Any] | str:
    """The JSON node of a component: ``{"$tag", "$lib", "props", "children"}``.

    ``libraries`` are the allowed ``library_key`` values; by default those of
    the default ``UICatalog`` (every ``mn.*`` library, lucide icons, React).
    Named inputs get ``"$input": true`` so the browser collects their values.
    """
    allowed = _allowed_libraries() if libraries is None else libraries
    return _tree(component, allowed)


def card_payload(
    component: rx.Component,
    summary: str = "",
    libraries: Collection[str] | None = None,
) -> dict[str, Any]:
    """Tool result that ``ck.card_renderers`` draws as a card.

    ``summary`` is the text the model reads about the card; keep it short.
    ``libraries`` works as in ``component_tree``.
    """
    return {
        CARD_MARKER: CARD_VERSION,
        "summary": summary,
        "tree": component_tree(component, libraries),
    }


def is_card(value: object) -> bool:
    """Whether a tool result is a card payload."""
    return isinstance(value, dict) and value.get(CARD_MARKER) == CARD_VERSION
