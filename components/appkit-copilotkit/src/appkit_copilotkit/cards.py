"""Chat cards built from ``mn.*`` components and sent as JSON data.

An agent tool builds a card with ``mn.*`` (and ``rx.icon`` / plain ``rx.el``)
components, turns it into data with ``card_payload`` and returns it.
``ck.card_renderers`` draws the same Mantine components in the chat message.
The card is part of the tool result, so it stays in the chat history.

Cards are data, not live components: every prop must be a literal value
(no state vars, no ``rx.cond``/``rx.foreach``) and there are no event handlers.
"""

from typing import Any

import reflex as rx
from reflex.vars.base import LiteralVar, Var
from reflex_components_core.base.bare import Bare

CARD_MARKER = "appkit_card"
CARD_VERSION = 1

# Package name (without version) -> library key the browser renderer knows.
_LIBRARIES = {
    "@mantine/core": "core",
    "@mantine/charts": "charts",
    "lucide-react": "icon",
    "react": "react",
}
HTML_TAGS = frozenset(
    {
        "div", "span", "p", "strong", "em", "b", "i", "u", "small", "br", "hr",
        "ul", "ol", "li", "code", "pre", "blockquote", "h1", "h2", "h3", "h4",
        "h5", "h6", "table", "thead", "tbody", "tr", "th", "td", "a", "img",
    }
)  # fmt: skip


class CardError(ValueError):
    """The component cannot be sent as a card."""


def _package(library: str) -> str:
    """``@mantine/core@9.7.3`` -> ``@mantine/core``, ``lucide-react@1`` -> ..."""
    name, sep, _version = library.rpartition("@")
    return name if sep and name else library


def _library_key(component: rx.Component) -> str:
    library = getattr(component, "library", None)
    tag = component.tag or ""
    if library is None:
        if tag in HTML_TAGS:
            return "html"
        msg = f"<{tag}> is not an allowed HTML element in a card"
        raise CardError(msg)
    key = _LIBRARIES.get(_package(library))
    if key is None:
        msg = (
            f"{type(component).__name__} comes from {library}; cards support "
            "@mantine/core, @mantine/charts, lucide-react icons and plain HTML"
        )
        raise CardError(msg)
    return key


def _value(value: Any, where: str) -> Any:
    """A JSON value for a prop; nested components become nodes."""
    if isinstance(value, rx.Component):
        return component_tree(value)
    if isinstance(value, LiteralVar):
        return _value(value._var_value, where)  # noqa: SLF001
    if isinstance(value, Var):
        msg = f"{where} is not a literal value ({value}); cards cannot use state"
        raise CardError(msg)
    if isinstance(value, dict):
        return {str(k): _value(v, where) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [_value(v, where) for v in value]
    return value


def component_tree(component: rx.Component) -> dict[str, Any] | str:
    """The JSON node of a component: ``{"$tag", "$lib", "props", "children"}``."""
    if isinstance(component, Bare):
        contents = _value(component.contents, "text")
        if isinstance(contents, dict):
            return contents
        return "" if contents is None else str(contents)
    name = type(component).__name__
    if component.event_triggers:
        events = ", ".join(sorted(component.event_triggers))
        msg = f"{name} has event handlers ({events}); cards cannot run events"
        raise CardError(msg)
    library = _library_key(component)
    props = {
        key: _value(var, f"{name}.{key}")
        for key, var in component._render().props.items()  # noqa: SLF001
    }
    return {
        "$tag": component.tag,
        "$lib": library,
        "props": props,
        "children": [component_tree(child) for child in component.children],
    }


def card_payload(component: rx.Component, summary: str = "") -> dict[str, Any]:
    """Tool result that ``ck.card_renderers`` draws as a card.

    ``summary`` is the text the model reads about the card; keep it short.
    """
    return {
        CARD_MARKER: CARD_VERSION,
        "summary": summary,
        "tree": component_tree(component),
    }


def is_card(value: object) -> bool:
    """Whether a tool result is a card payload."""
    return isinstance(value, dict) and value.get(CARD_MARKER) == CARD_VERSION
