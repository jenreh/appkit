"""File types, extraction in its own process, passages."""

import io

import _documents as documents
import pytest
from pypdf import PdfReader, PdfWriter

from appkit_copilotkit_assistant.files import sandbox
from appkit_copilotkit_assistant.files.chunking import PASSAGE_CHARS, passages
from appkit_copilotkit_assistant.files.extraction import extract_pages
from appkit_copilotkit_assistant.files.index import fuse_rankings
from appkit_copilotkit_assistant.files.kinds import FileRejectedError, detect_kind
from appkit_copilotkit_assistant.files.pages import PART_CHARS, Page
from appkit_copilotkit_assistant.files.sandbox import read_pages
from appkit_copilotkit_assistant.files.service import safe_name
from appkit_copilotkit_assistant.files.toolset import READ_CHARS, joined_pages


async def read(name: str, data: bytes, *, max_chars: int = 100_000) -> list[Page]:
    kind = detect_kind(name, data)
    return await read_pages(kind, data, max_chars=max_chars, timeout_s=30)


@pytest.mark.parametrize(
    ("name", "data", "code"),
    [
        ("tool.exe", b"MZ", "file_type_unsupported"),
        ("no-extension", b"text", "file_type_unsupported"),
        ("fake.pdf", b"<html>", "file_content_mismatch"),
        ("fake.docx", documents.xlsx(), "file_content_mismatch"),
        ("broken.docx", b"PK\x03\x04broken", "file_content_mismatch"),
        ("binary.txt", b"a\x00b", "file_content_mismatch"),
        ("script.png", b"<svg onload=alert(1)>", "file_content_mismatch"),
    ],
    ids=["type", "no type", "pdf", "docx", "zip", "text", "image"],
)
def test_the_content_must_match_the_name(name: str, data: bytes, code: str) -> None:
    with pytest.raises(FileRejectedError) as refused:
        detect_kind(name, data)
    assert refused.value.code == code


async def test_every_kind_gives_its_text() -> None:
    assert await read("a.pdf", documents.pdf("First page", "Second")) == [
        Page(1, "First page"),
        Page(2, "Second"),
    ]
    [word] = await read("a.docx", documents.docx("Guten Tag"))
    assert "# Bericht" in word.text
    assert "Guten Tag" in word.text
    assert "Umsatz | 42" in word.text
    assert await read("a.xlsx", documents.xlsx()) == [
        Page(1, "Monat | Umsatz\nJanuar | 17", "Zahlen"),
        Page(2, "nichts", "Notizen"),
    ]
    first, second = await read("a.pptx", documents.pptx("Eins", "Zwei"))
    assert (first.text, second.number) == ("Eins\nNotiz zu Eins", 2)
    assert await read("a.md", "\ufeffGrüße".encode()) == [Page(1, "Grüße")]
    assert await read("a.csv", "Größe;1".encode("cp1252")) == [Page(1, "Größe;1")]
    assert await read("a.txt", "Grüße".encode("utf-16")) == [Page(1, "Grüße")]
    assert await read("a.png", documents.PNG) == []


async def test_long_texts_are_cut_into_parts_and_at_the_limit() -> None:
    text = "wort " * 4000
    parts = await read("a.txt", text.encode())
    assert "".join(part.text for part in parts) == text
    assert all(len(part.text) <= PART_CHARS for part in parts)
    limited = await read("a.txt", text.encode(), max_chars=100)
    assert sum(len(part.text) for part in limited) == 100
    # All pages of a PDF count, even if their text is not kept.
    assert len(await read("a.pdf", documents.pdf("One", "Two"), max_chars=3)) == 2


async def test_a_locked_pdf_is_refused() -> None:
    writer = PdfWriter(clone_from=PdfReader(io.BytesIO(documents.pdf("Secret"))))
    writer.encrypt("password", algorithm="RC4-128")
    buffer = io.BytesIO()
    writer.write(buffer)
    with pytest.raises(FileRejectedError) as refused:
        await read("a.pdf", buffer.getvalue())
    assert refused.value.code == "file_password_protected"


@pytest.mark.parametrize(
    ("name", "data", "code"),
    [
        ("broken.pdf", b"%PDF-1.4 nothing else", "file_unreadable"),
        ("bomb.docx", documents.zip_bomb(), "file_too_complex"),
    ],
    ids=["broken", "bomb"],
)
async def test_hostile_files_are_refused(name: str, data: bytes, code: str) -> None:
    with pytest.raises(FileRejectedError) as refused:
        await read(name, data)
    assert refused.value.code == code


async def test_a_reader_that_hangs_or_dies_is_stopped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kind = detect_kind("a.txt", b"x")
    with pytest.raises(FileRejectedError) as slow:
        await read_pages(kind, b"x", max_chars=10, timeout_s=0.001)
    assert slow.value.code == "file_too_complex"
    monkeypatch.setattr(sandbox, "_MODULE", "no_such_module")
    with pytest.raises(FileRejectedError) as dead:
        await read_pages(kind, b"x", max_chars=10, timeout_s=30)
    assert dead.value.code == "file_unreadable"


def test_texts_lose_what_a_database_cannot_hold() -> None:
    assert extract_pages("text", b"a\x00b", 10) == [Page(1, "ab")]


def test_passages_overlap_and_keep_their_page() -> None:
    pages = [Page(1, "Satz eins. " * 200), Page(2, "Kurz", "Blatt"), Page(3, "  ")]
    found = list(passages(pages))
    assert all(len(p.text) <= PASSAGE_CHARS for p in found)
    assert [(p.page, p.title) for p in found][-1] == (2, "Blatt")
    first, second = found[:2]
    assert second.text[:50] in first.text


def test_rankings_are_fused() -> None:
    assert fuse_rankings([[1, 2, 3], [3, 1, 4]], limit=3) == [1, 3, 2]
    assert fuse_rankings([[], []], limit=3) == []


def test_reading_goes_on_where_it_was_cut() -> None:
    pages = [Page(n, str(n) * 12_000) for n in range(1, 5)]
    text = joined_pages(pages, 1, None)
    assert len(text) < READ_CHARS + 100
    assert "first_page=3" in text
    assert "--- page 4 ---" in joined_pages(pages, 4, 4)
    assert len(joined_pages([Page(1, "x" * 90_000)], 1, None)) == READ_CHARS


@pytest.mark.parametrize(
    ("name", "safe"),
    [
        ("C:\\temp\\Bericht 1.pdf", "Bericht 1.pdf"),
        ("../../etc/passwd.txt", "passwd.txt"),
        ('a"]\n<b>.md', "a b .md"),
    ],
)
def test_names_are_harmless(name: str, safe: str) -> None:
    assert safe_name(name) == safe
    assert len(safe_name("x" * 500 + ".pdf")) == 200
    assert safe_name("x" * 500 + ".pdf").endswith(".pdf")
