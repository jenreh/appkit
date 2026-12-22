"""Tools with which a model reads the files of its thread."""

from collections.abc import Mapping
from typing import Any, Final
from uuid import UUID

from pydantic_ai import FunctionToolset, ModelRetry

from appkit_copilotkit_assistant.files.pages import Page
from appkit_copilotkit_assistant.files.service import FileService, StoredFile

MAX_HITS: Final = 8
READ_CHARS: Final = 30_000
_INSTRUCTIONS: Final = (
    "The user attached files. Use `search_files` to find passages and "
    "`read_file` to read pages in full, for example for a summary. Name the "
    "file and page your answer relies on."
)


def _page_text(page: Page) -> str:
    title = f" ({page.title})" if page.title else ""
    return f"--- page {page.number}{title} ---\n{page.text.strip()}"


def joined_pages(pages: list[Page], first: int, last: int | None) -> str:
    """Pages ``first`` to ``last``, as many as fit, and where to go on."""
    wanted = [p for p in pages if p.number >= first and (not last or p.number <= last)]
    texts: list[str] = []
    left = READ_CHARS
    for page in wanted:
        text = _page_text(page)
        if texts and len(text) > left:
            texts.append(f"[Cut here. Go on with first_page={page.number}.]")
            break
        texts.append(text[:READ_CHARS])
        left -= len(text)
    return "\n\n".join(texts)


def file_toolset(
    service: FileService, user_id: int, thread_id: str, files: Mapping[UUID, StoredFile]
) -> FunctionToolset[Any]:
    """Tools for one run that reach only ``files`` of this user and thread."""

    async def search_files(query: str) -> list[dict[str, Any]] | str:
        """Find passages in the attached files, by words and by meaning.

        Args:
            query: What to look for, in the language of the files.
        """
        hits = await service.search(user_id, thread_id, query, limit=MAX_HITS)
        if not hits:
            return "Nothing found. Try other words or read_file."
        return [
            {
                "file": hit.file_name,
                "file_id": str(hit.file_id),
                "page": hit.page,
                **({"title": hit.title} if hit.title else {}),
                "text": hit.text,
            }
            for hit in hits
        ]

    async def read_file(
        file_id: str, first_page: int = 1, last_page: int | None = None
    ) -> str:
        """Read pages (slides, sheets or parts) of an attached file.

        Args:
            file_id: Id of the file, as in the message or a search result.
            first_page: Number of the first page to read.
            last_page: Number of the last page; without it, up to the end.
        """
        file = next((f for key, f in files.items() if str(key) == file_id), None)
        if file is None:
            known = ", ".join(f"{f.name}: {f.file_id}" for f in files.values())
            raise ModelRetry(f"Unknown file_id. The files are: {known}")
        pages = await service.pages(user_id, file.file_id)
        text = joined_pages(pages, first_page, last_page)
        if not text:
            raise ModelRetry(f"The file has the pages 1 to {file.page_count}")
        return text

    return FunctionToolset([search_files, read_file], instructions=_INSTRUCTIONS)
