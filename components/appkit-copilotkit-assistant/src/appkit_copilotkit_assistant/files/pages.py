"""The text of a file as numbered pages, slides, sheets or parts."""

from collections.abc import Iterable
from typing import Final, NamedTuple

PART_CHARS: Final = 6000


class Page(NamedTuple):
    number: int
    text: str
    title: str = ""
    """The name of a sheet, if the page has one."""


def split_text(text: str, size: int, *, breaks: tuple[str, ...]) -> list[str]:
    """Cut ``text`` into pieces of at most ``size`` characters.

    Each cut is made at the best of ``breaks`` in the second half of a piece,
    so the pieces joined give the text again.
    """
    pieces: list[str] = []
    start = 0
    while len(text) - start > size:
        end = start + size
        for mark in breaks:
            found = text.rfind(mark, start + size // 2, end)
            if found >= 0:
                end = found + len(mark)
                break
        pieces.append(text[start:end])
        start = end
    pieces.append(text[start:])
    return pieces


def numbered_parts(sections: Iterable[tuple[str, str]]) -> list[Page]:
    """Pages for (title, text) pairs that have no page numbers of their own."""
    parts = (
        (title, part)
        for title, text in sections
        for part in split_text(text, PART_CHARS, breaks=("\n\n", "\n", " "))
        if part.strip()
    )
    return [Page(number, part, title) for number, (title, part) in enumerate(parts, 1)]
