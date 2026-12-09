"""Mantine emoji pickers (``@mantine/emoji``, Mantine 9.8).

A local JSX wrapper feeds the ``@emoji-mart/data`` set (through Mantine's
``emojiMartAdapter``) when no ``data`` prop is given.

https://mantine.dev/x/emoji-picker/
"""

from __future__ import annotations

from typing import Any

import reflex as rx
from reflex.event import EventHandler
from reflex.vars.base import Var

from appkit_mantine.base import (
    MANTINE_VERSION,
    MantineInputComponentBase,
    MantineLayoutComponentBase,
)

EMOJI_LIBRARY = f"@mantine/emoji@{MANTINE_VERSION}"
EMOJI_MART_DATA_LIBRARY = "@emoji-mart/data@1.2.1"

# importable_path omits the ?v= content hash, which Vite would treat as an
# optimized-dep URL and cache immutably, pinning a stale React instance.
_JSX_IMPORT = rx.asset("emoji_picker.jsx", shared=True).importable_path

_EMOJI_DEPENDENCIES: list[str] = [
    f"@mantine/core@{MANTINE_VERSION}",
    f"@mantine/hooks@{MANTINE_VERSION}",
    EMOJI_LIBRARY,
    EMOJI_MART_DATA_LIBRARY,
]


def _nullable_value(value: Var) -> list[Var]:
    return [Var(f"({value} ?? '')", _var_type=str)]


class EmojiPicker(MantineLayoutComponentBase):
    """Searchable emoji grid with categories, skin tones and preview.

    ``on_emoji_select`` receives ``{id, name, emoji, keywords, skins,
    version}``; the character is under ``"emoji"``.
    """

    library = _JSX_IMPORT
    tag = "EmojiPicker"
    lib_dependencies = _EMOJI_DEPENDENCIES

    data: Var[dict[str, Any] | Any] = None
    """``{categories, emojis}`` data; defaults to the emoji-mart set."""

    columns: Var[int] = None
    emoji_size: Var[int] = None
    with_search: Var[bool] = None
    with_category_nav: Var[bool] = None
    with_preview: Var[bool] = None
    with_skin_tone_selector: Var[bool] = None
    skin_tone: Var[int] = None
    default_skin_tone: Var[int] = None
    search_value: Var[str] = None
    search_placeholder: Var[str] = None
    empty_search_content: Var[Any] = None
    with_unsupported_detection: Var[bool] = None
    """Hide emojis the browser cannot render."""

    auto_focus: Var[bool] = None
    scroll_area_props: Var[dict[str, Any]] = None
    category_labels: Var[dict[str, str]] = None
    labels: Var[dict[str, str]] = None
    size: Var[str] = None
    search_input_props: Var[dict[str, Any]] = None

    on_emoji_select: EventHandler[lambda emoji: [emoji]] = None
    on_skin_tone_change: EventHandler[lambda skin_tone: [skin_tone]] = None
    on_search_change: EventHandler[lambda value: [value]] = None


class EmojiPickerPopover(EmojiPicker):
    """Emoji picker in a popover; the children are the trigger."""

    tag = "EmojiPickerPopover"

    popover_props: Var[dict[str, Any]] = None
    opened: Var[bool] = None
    default_opened: Var[bool] = None
    close_on_select: Var[bool] = None

    on_opened_change: EventHandler[lambda opened: [opened]] = None


class EmojiPickerInput(MantineInputComponentBase):
    """Input with an emoji picker dropdown; the value is the emoji character."""

    library = _JSX_IMPORT
    tag = "EmojiPickerInput"
    lib_dependencies = _EMOJI_DEPENDENCIES

    data: Var[dict[str, Any] | Any] = None
    """``{categories, emojis}`` data; defaults to the emoji-mart set."""

    value: Var[str | None] = None
    default_value: Var[str | None] = None
    clearable: Var[bool] = None
    clear_button_props: Var[dict[str, Any]] = None
    popover_props: Var[dict[str, Any]] = None
    opened: Var[bool] = None
    default_opened: Var[bool] = None
    close_on_select: Var[bool] = None
    picker_props: Var[dict[str, Any]] = None
    """Props forwarded to the inner EmojiPicker (camelCase keys)."""

    on_change: EventHandler[_nullable_value] = None
    """Called with the emoji character (``""`` when cleared)."""

    on_emoji_select: EventHandler[lambda emoji: [emoji]] = None
    on_opened_change: EventHandler[lambda opened: [opened]] = None


emoji_picker = EmojiPicker.create
emoji_picker_input = EmojiPickerInput.create
emoji_picker_popover = EmojiPickerPopover.create
