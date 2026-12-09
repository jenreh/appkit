"""Mantine Mentions — textarea with trigger-based suggestions (Mantine 9.8).

``Mentions`` reads its ``Mentions.Mention`` children by element type, so the
subtree is memoized as one unit: a separately memoized ``Mention`` child would
render as a different component type and be ignored.

https://mantine.dev/core/mentions/
"""

from __future__ import annotations

from typing import Any, Literal

import reflex as rx
from reflex.constants.compiler import MemoizationMode
from reflex.event import EventHandler
from reflex.vars.base import Var

from appkit_mantine.base import MantineComponentBase, MantineInputComponentBase


def _mentions_value(payload: Var) -> list[Var]:
    """Forward the markup value (``@[Display](id)``) of the change payload."""
    return [Var(f"({payload}?.value ?? '')", _var_type=str)]


class Mentions(MantineInputComponentBase):
    """Mantine Mentions — textarea that suggests items after a trigger.

    Mentions are stored as ``@[Display](id)`` markup in the value.

    Example:
        ```python
        mn.mentions(
            mn.mentions.mention(trigger="@", data=[{"id": "1", "display": "Ann"}]),
            mn.mentions.mention(trigger="#", data=[{"id": "t1", "display": "ui"}]),
            label="Comment",
            value=State.comment,
            on_change=State.set_comment,
        )
        ```
    """

    tag = "Mentions"

    _memoization_mode = MemoizationMode(recursive=False)

    value: Var[str] = None
    default_value: Var[str] = None

    single_line: Var[bool] = None
    """Render a single-line input instead of a textarea."""

    min_rows: Var[int] = None
    max_rows: Var[int] = None
    anchor_mode: Var[Literal["caret", "left"]] = None
    """Anchor the dropdown at the caret or at the left edge."""

    suggestions_placement: Var[Literal["auto", "above", "below"]] = None
    suggestions_display: Var[Literal["overlay", "inline"]] = None
    """``"inline"`` shows the first suggestion as ghost text."""

    filter: Var[Any] = None
    """JS function ``({query, items}) => items`` or ``False`` to disable the
    built-in filter."""

    nothing_found_message: Var[Any] = None
    loading_message: Var[Any] = None
    error_message: Var[Any] = None
    render_mention: Var[Any] = None
    """JS function ``({id, display, trigger}) => ReactNode`` for highlights."""

    max_dropdown_height: Var[str | int] = None
    combobox_props: Var[dict] = None
    a11y_suggestions_list_label: Var[str] = None
    mode: Var[Literal["interactive", "static"]] = None
    """``"static"`` renders the value read-only with highlighted mentions."""

    on_change: EventHandler[_mentions_value] = None
    """Called with the markup value."""

    on_selection_change: EventHandler[lambda selection, _mentions: [selection]] = None
    """Called with ``{start, end}`` of the caret selection."""


class Mention(MantineComponentBase):
    """Mantine ``Mentions.Mention`` — one suggestion source of a Mentions."""

    tag = "Mentions.Mention"

    trigger: Var[str | Any] = None
    """Trigger character, e.g. ``"@"`` or ``"#"`` (default ``"@"``)."""

    data: Var[list[dict[str, Any]] | Any] = None
    """``[{"id": ..., "display": ...}]`` or a JS function
    ``(query, {signal}) => items | Promise<items>`` for async sources."""

    markup: Var[str | Any] = None
    """Serialization template, default ``"@[__display__](__id__)"``."""

    display_transform: Var[Any] = None
    with_trigger: Var[bool] = None
    """Keep the trigger character in the displayed mention."""

    render_suggestion: Var[Any] = None
    render_empty: Var[Any] = None
    render_error: Var[Any] = None
    append_space_on_add: Var[bool] = None
    debounce_ms: Var[int] = None
    max_suggestions: Var[int] = None
    allow_space_in_query: Var[bool] = None
    ignore_accents: Var[bool] = None

    on_add: EventHandler[lambda item: [item]] = None
    """Called with ``{id, display, startPos, endPos}`` of the added mention."""


class MentionsNamespace(rx.ComponentNamespace):
    """Namespace exposing ``mentions`` and ``mentions.mention``."""

    __call__ = staticmethod(Mentions.create)
    mention = staticmethod(Mention.create)


mentions = MentionsNamespace()
