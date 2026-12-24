"""The file types users may upload, recognised by content, not by name alone."""

import io
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import PurePath
from typing import Final

_OOXML: Final = "application/vnd.openxmlformats-officedocument"
_PDF_HEADER_RANGE: Final = 1024


class FileRejectedError(Exception):
    """An upload is refused; ``code`` reaches the browser."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _zip_with(member: str) -> Callable[[bytes], bool]:
    def matches(data: bytes) -> bool:
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                return member in archive.namelist()
        except (zipfile.BadZipFile, ValueError, OSError):
            return False

    return matches


def _starts_with(*magic: bytes) -> Callable[[bytes], bool]:
    return lambda data: data.startswith(magic)


def _is_text(data: bytes) -> bool:
    return b"\x00" not in data or data.startswith((b"\xff\xfe", b"\xfe\xff"))


def _is_webp(data: bytes) -> bool:
    return data[:4] == b"RIFF" and data[8:12] == b"WEBP"


@dataclass(frozen=True)
class FileKind:
    name: str
    media_type: str
    extensions: tuple[str, ...]
    matches: Callable[[bytes], bool]

    @property
    def is_image(self) -> bool:
        return self.media_type.startswith("image/")


PDF: Final = FileKind(
    "pdf",
    "application/pdf",
    (".pdf",),
    lambda data: b"%PDF-" in data[:_PDF_HEADER_RANGE],
)
KINDS: Final = (
    PDF,
    FileKind("png", "image/png", (".png",), _starts_with(b"\x89PNG\r\n\x1a\n")),
    FileKind("jpeg", "image/jpeg", (".jpg", ".jpeg"), _starts_with(b"\xff\xd8\xff")),
    FileKind("gif", "image/gif", (".gif",), _starts_with(b"GIF87a", b"GIF89a")),
    FileKind("webp", "image/webp", (".webp",), _is_webp),
    FileKind(
        "docx",
        f"{_OOXML}.wordprocessingml.document",
        (".docx",),
        _zip_with("word/document.xml"),
    ),
    FileKind(
        "xlsx",
        f"{_OOXML}.spreadsheetml.sheet",
        (".xlsx",),
        _zip_with("xl/workbook.xml"),
    ),
    FileKind(
        "pptx",
        f"{_OOXML}.presentationml.presentation",
        (".pptx",),
        _zip_with("ppt/presentation.xml"),
    ),
    FileKind("csv", "text/csv", (".csv",), _is_text),
    FileKind("markdown", "text/markdown", (".md",), _is_text),
    FileKind("text", "text/plain", (".txt",), _is_text),
)
ACCEPT: Final = ",".join(ext for kind in KINDS for ext in kind.extensions)
"""For the ``accept`` attribute of a file input."""


def detect_kind(name: str, data: bytes) -> FileKind:
    """The kind that the name claims, if the content agrees.

    Raises:
        FileRejectedError: If the type is unknown or the content is another.
    """
    extension = PurePath(name).suffix.lower()
    for kind in KINDS:
        if extension in kind.extensions:
            if kind.matches(data):
                return kind
            raise FileRejectedError(
                "file_content_mismatch", f"The content is not {kind.name}"
            )
    raise FileRejectedError("file_type_unsupported", "Files of this type do not work")
