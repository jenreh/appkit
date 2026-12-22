"""Read the text of documents. Runs as a process of its own.

``python -m appkit_copilotkit_assistant.files.extraction <kind> <max chars>``
reads the file from stdin and writes its pages, or an error code, as JSON.
Import it for tests only: a hostile file may use up memory and time.
"""

import contextlib
import io
import json
import sys
import zipfile
from collections.abc import Callable, Iterable, Iterator
from typing import Any, Final

from appkit_copilotkit_assistant.files.pages import Page, numbered_parts

MAX_UNPACKED_BYTES: Final = 300 * 1024 * 1024
MAX_MEMORY_BYTES: Final = 2 * 1024 * 1024 * 1024


class ExtractionError(Exception):
    """The file cannot be read; the message is an error code."""


class _Budget:
    """Ends the reading once enough text was found."""

    def __init__(self, chars: int) -> None:
        self.left = chars

    def take(self, texts: Iterable[str]) -> Iterator[str]:
        for text in texts:
            if self.left <= 0:
                return
            yield text[: self.left]
            self.left -= len(text)


def _pdf(data: bytes, budget: _Budget) -> list[Page]:
    from pypdf import PdfReader  # noqa: PLC0415
    from pypdf.errors import DependencyError, FileNotDecryptedError  # noqa: PLC0415

    try:
        reader = PdfReader(io.BytesIO(data))
        texts = (page.extract_text() for page in reader.pages)
        pages = [Page(n, text) for n, text in enumerate(budget.take(texts), 1)]
        # Pages beyond the budget still count, for the page limit of models.
        missing = range(len(pages) + 1, len(reader.pages) + 1)
        return pages + [Page(number, "") for number in missing]
    except (DependencyError, FileNotDecryptedError) as exc:
        raise ExtractionError("file_password_protected") from exc


def _row(cells: Iterable[Any]) -> str:
    return " | ".join("" if cell is None else str(cell).strip() for cell in cells)


def _table(table: Any) -> Iterator[str]:
    for row in table.rows:
        yield _row(cell.text for cell in row.cells)


def _docx(data: bytes, budget: _Budget) -> list[Page]:
    from docx import Document  # noqa: PLC0415
    from docx.table import Table  # noqa: PLC0415

    def lines() -> Iterator[str]:
        for block in Document(io.BytesIO(data)).iter_inner_content():
            if isinstance(block, Table):
                yield from _table(block)
                yield ""
            elif block.text.strip():
                style = (block.style.name if block.style else "") or ""
                yield f"# {block.text}" if style.startswith("Heading") else block.text
                yield ""

    return numbered_parts([("", "\n".join(budget.take(lines())))])


def _pptx(data: bytes, budget: _Budget) -> list[Page]:
    from pptx import Presentation  # noqa: PLC0415

    def shape_lines(shapes: Iterable[Any]) -> Iterator[str]:
        for shape in shapes:
            if hasattr(shape, "shapes"):
                yield from shape_lines(shape.shapes)
            elif shape.has_text_frame:
                yield shape.text_frame.text
            elif getattr(shape, "has_table", False):
                yield from _table(shape.table)

    def slide_text(slide: Any) -> str:
        lines = [line for line in shape_lines(slide.shapes) if line.strip()]
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            lines.append(slide.notes_slide.notes_text_frame.text)
        return "\n".join(lines)

    slides = (slide_text(slide) for slide in Presentation(io.BytesIO(data)).slides)
    return [Page(number, text) for number, text in enumerate(budget.take(slides), 1)]


def _xlsx(data: bytes, budget: _Budget) -> list[Page]:
    from openpyxl import load_workbook  # noqa: PLC0415

    book = load_workbook(io.BytesIO(data), read_only=True, data_only=True)

    def lines(sheet: Any) -> Iterator[str]:
        for cells in sheet.iter_rows(values_only=True):
            if any(cell is not None for cell in cells):
                yield _row(cells)

    return numbered_parts(
        (sheet.title, "\n".join(budget.take(lines(sheet)))) for sheet in book.worksheets
    )


def _text(data: bytes, budget: _Budget) -> list[Page]:
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = data.decode("utf-16", errors="replace")
    else:
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = data.decode("cp1252", errors="replace")
    return numbered_parts([("", "".join(budget.take([text])))])


_READERS: Final[dict[str, Callable[[bytes, _Budget], list[Page]]]] = {
    "pdf": _pdf,
    "docx": _docx,
    "pptx": _pptx,
    "xlsx": _xlsx,
    "csv": _text,
    "markdown": _text,
    "text": _text,
}


def _check_archive(data: bytes) -> None:
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        unpacked = sum(info.file_size for info in archive.infolist())
    if unpacked > MAX_UNPACKED_BYTES:
        raise ExtractionError("file_too_complex")


def _clean(text: str) -> str:
    """Without what a database or JSON cannot hold."""
    return text.replace("\x00", "").encode("utf-8", "ignore").decode()


def extract_pages(kind: str, data: bytes, max_chars: int) -> list[Page]:
    """The text of a file; empty for kinds without text.

    Raises:
        ExtractionError: If the file cannot be read.
    """
    reader = _READERS.get(kind)
    if reader is None:
        return []
    try:
        if data.startswith(b"PK"):
            _check_archive(data)
        pages = reader(data, _Budget(max_chars))
    except ExtractionError:
        raise
    except Exception as exc:
        raise ExtractionError("file_unreadable") from exc
    return [Page(page.number, _clean(page.text), _clean(page.title)) for page in pages]


def _limit_memory() -> None:
    import resource  # noqa: PLC0415

    # macOS does not support it; there only the time limit applies.
    with contextlib.suppress(ValueError, OSError):
        resource.setrlimit(resource.RLIMIT_AS, (MAX_MEMORY_BYTES, MAX_MEMORY_BYTES))


def main() -> None:
    _limit_memory()
    kind, max_chars = sys.argv[1], int(sys.argv[2])
    try:
        pages = extract_pages(kind, sys.stdin.buffer.read(), max_chars)
        answer: dict[str, Any] = {"pages": pages}
    except ExtractionError as exc:
        answer = {"error": str(exc)}
    sys.stdout.write(json.dumps(answer))


if __name__ == "__main__":
    main()
