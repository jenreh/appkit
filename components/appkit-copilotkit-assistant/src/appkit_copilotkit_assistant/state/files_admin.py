"""The files of all users, for administrators."""

import logging
from collections.abc import AsyncGenerator, Iterable
from typing import Any, Final
from uuid import UUID

import reflex as rx
from pydantic import BaseModel

from appkit_auth.users import UserNotFoundError
from appkit_auth.wiring import get_user_service
from appkit_copilotkit_assistant.files.service import StoredFile
from appkit_copilotkit_assistant.setup import assistant_files
from appkit_user.authentication.access import admin_state
from appkit_user.authentication.decorators import requires_admin

logger = logging.getLogger(__name__)

MAX_ROWS: Final = 500


class FileRow(BaseModel):
    file_id: str
    name: str
    user: str
    thread: str
    size: str
    searchable_by_meaning: bool
    uploaded: str
    expires: str


def readable_size(size: float) -> str:
    """For example ``1,5 MB``."""
    units = ["B", "KB", "MB", "GB"]
    while size >= 1024 and len(units) > 1:  # noqa: PLR2004
        size /= 1024
        units.pop(0)
    digits = 0 if units[0] == "B" else 1
    return f"{size:.{digits}f} {units[0]}".replace(".", ",")


async def _user_names(user_ids: Iterable[int]) -> dict[int, str]:
    names = {}
    for user_id in set(user_ids):
        try:
            user = await get_user_service().get(user_id)
            names[user_id] = user.name or user.email or str(user_id)
        except UserNotFoundError:
            names[user_id] = f"Gelöscht ({user_id})"
    return names


def _row(file: StoredFile, user: str) -> FileRow:
    return FileRow(
        file_id=str(file.file_id),
        name=file.name,
        user=user,
        thread=file.thread_id[:8],
        size=readable_size(file.size),
        searchable_by_meaning=file.searchable_by_meaning,
        uploaded=file.created_at.strftime("%d.%m.%Y"),
        expires=file.expires_at.strftime("%d.%m.%Y"),
    )


@admin_state
class FilesAdminState(rx.State):
    files: list[FileRow] = []
    summary: str = ""
    search: str = ""
    loading: bool = False

    @rx.var
    def shown_files(self) -> list[FileRow]:
        """The files whose name, user or thread contains the search text."""
        wanted = self.search.strip().lower()
        return [
            f for f in self.files if wanted in f"{f.name}\n{f.user}\n{f.thread}".lower()
        ]

    @rx.event
    @requires_admin
    async def load(self) -> AsyncGenerator[Any]:
        self.loading = True
        yield
        await self._refresh()
        self.loading = False

    @rx.event
    @requires_admin
    async def set_search(self, text: str) -> None:
        self.search = text

    @rx.event
    @requires_admin
    async def delete_file(self, file_id: str) -> Any:
        deleted = await assistant_files().delete_any(UUID(file_id))
        await self._refresh()
        if deleted:
            return rx.toast.info("Datei gelöscht.", position="top-right")
        return rx.toast.error("Datei nicht gefunden.", position="top-right")

    @rx.event
    @requires_admin
    async def delete_expired(self) -> Any:
        """What the scheduled cleanup does, right now."""
        deleted = await assistant_files().delete_expired()
        await self._refresh()
        return rx.toast.info(
            f"{deleted} abgelaufene Dateien gelöscht.", position="top-right"
        )

    async def _refresh(self) -> None:
        files = await assistant_files().newest_files(MAX_ROWS)
        names = await _user_names(file.user_id for file in files)
        self.files = [_row(file, names[file.user_id]) for file in files]
        size = readable_size(sum(file.size for file in files))
        newest = "Die neuesten " if len(files) == MAX_ROWS else ""
        self.summary = f"{newest}{len(files)} Dateien, {size}"
