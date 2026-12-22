"""Cut pages into passages that are small enough to search."""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Final

from appkit_copilotkit_assistant.files.pages import Page, split_text

PASSAGE_CHARS: Final = 1200
OVERLAP_CHARS: Final = 200


@dataclass(frozen=True)
class Passage:
    page: int
    text: str
    title: str = ""


def _overlap(text: str) -> str:
    """The end of ``text``, from the start of a word."""
    tail = text[-OVERLAP_CHARS:]
    return tail[tail.find(" ") + 1 :] if len(text) > OVERLAP_CHARS else tail


def passages(pages: Iterable[Page]) -> Iterator[Passage]:
    """Passages of the pages; each repeats the end of the one before it."""
    for page in pages:
        before = ""
        for piece in split_text(
            page.text,
            PASSAGE_CHARS - OVERLAP_CHARS,
            breaks=("\n\n", "\n", ". ", " "),
        ):
            if piece.strip():
                yield Passage(page.number, f"{before}{piece}".strip(), page.title)
            before = _overlap(piece)
