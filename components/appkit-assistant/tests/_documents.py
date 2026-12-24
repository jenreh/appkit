"""Small real documents."""

import io
import zipfile
from typing import Any

from docx import Document
from openpyxl import Workbook
from pptx import Presentation

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16


def pdf(*pages: str) -> bytes:
    """A PDF with one line of text per page."""
    kids = " ".join(f"{4 + 2 * n} 0 R" for n in range(len(pages)))
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for number, text in enumerate(pages):
        content = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET" if text else ""
        objects.append(
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Contents {5 + 2 * number} 0 R "
            "/Resources << /Font << /F1 3 0 R >> >> >>"
        )
        objects.append(f"<< /Length {len(content)} >>\nstream\n{content}\nendstream")
    body, offsets = "%PDF-1.4\n", []
    for number, item in enumerate(objects, 1):
        offsets.append(len(body))
        body += f"{number} 0 obj\n{item}\nendobj\n"
    table = "".join(f"{offset:010} 00000 n \n" for offset in offsets)
    size = len(objects) + 1
    return (
        f"{body}xref\n0 {size}\n0000000000 65535 f \n{table}"
        f"trailer\n<< /Size {size} /Root 1 0 R >>\nstartxref\n{len(body)}\n%%EOF"
    ).encode()


def docx(*paragraphs: str) -> bytes:
    document = Document()
    document.add_heading("Bericht", level=1)
    for paragraph in paragraphs:
        document.add_paragraph(paragraph)
    table = document.add_table(rows=1, cols=2)
    table.cell(0, 0).text, table.cell(0, 1).text = "Umsatz", "42"
    return _saved(document)


def xlsx() -> bytes:
    book = Workbook()
    book.active.title = "Zahlen"
    book.active.append(["Monat", "Umsatz"])
    book.active.append(["Januar", 17])
    book.create_sheet("Notizen").append(["nichts"])
    return _saved(book)


def pptx(*titles: str) -> bytes:
    show = Presentation()
    for title in titles:
        slide = show.slides.add_slide(show.slide_layouts[5])
        slide.shapes.title.text = title
        slide.notes_slide.notes_text_frame.text = f"Notiz zu {title}"
    return _saved(show)


def zip_bomb() -> bytes:
    """A .docx whose content is far larger than the file."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for number in range(4):
            name = "word/document.xml" if number == 0 else f"word/{number}.xml"
            with archive.open(name, "w") as member:
                for _ in range(100):
                    member.write(b"\x20" * (1024 * 1024))
    return buffer.getvalue()


def _saved(document: Any) -> bytes:
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()
