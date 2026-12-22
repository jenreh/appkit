"""Everything that happens to an uploaded file."""

import datetime as dt
import json
import logging
import re
import uuid
from collections.abc import Collection
from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any, Final, Self
from uuid import UUID

from sqlalchemy import ColumnElement, delete, or_, select, update
from sqlalchemy.sql.elements import SQLCoreOperations

from appkit_commons.database.session import get_asyncdb_session
from appkit_copilotkit_assistant.configuration import FilesConfig
from appkit_copilotkit_assistant.files.blob_store import BlobStore
from appkit_copilotkit_assistant.files.chunking import passages
from appkit_copilotkit_assistant.files.entities import FileEntity
from appkit_copilotkit_assistant.files.index import FileIndex, SearchHit
from appkit_copilotkit_assistant.files.kinds import FileRejectedError, detect_kind
from appkit_copilotkit_assistant.files.pages import Page
from appkit_copilotkit_assistant.files.sandbox import read_pages

logger = logging.getLogger(__name__)

MAX_NAME_CHARS: Final = 200
UNSENT_LIFETIME: Final = dt.timedelta(days=1)
# Also counts uploads that the user took out of the composer again.
_UPLOADS_PER_SLOT: Final = 3
_UNSAFE_IN_NAMES: Final = re.compile(r'[\x00-\x1f\x7f<>"\[\]\\]+')

type Condition = ColumnElement[bool] | SQLCoreOperations[bool]


@dataclass(frozen=True)
class StoredFile:
    """What is known about a file without reading it."""

    file_id: UUID
    user_id: int
    thread_id: str
    name: str
    media_type: str
    size: int
    page_count: int
    char_count: int
    sent: bool
    searchable_by_meaning: bool
    created_at: dt.datetime
    expires_at: dt.datetime

    @classmethod
    def from_row(cls, row: FileEntity) -> Self:
        return cls(
            file_id=row.id,
            user_id=row.user_id,
            thread_id=row.thread_id,
            name=row.name,
            media_type=row.media_type,
            size=row.size,
            page_count=row.page_count,
            char_count=row.char_count,
            sent=row.sent,
            searchable_by_meaning=row.embedding_model is not None,
            created_at=row.created_at,
            expires_at=row.expires_at,
        )

    @property
    def is_image(self) -> bool:
        return self.media_type.startswith("image/")


def safe_name(name: str) -> str:
    """The bare file name, without characters that mean something elsewhere."""
    bare = PurePosixPath(name.replace("\\", "/")).name
    cleaned = " ".join(_UNSAFE_IN_NAMES.sub(" ", bare).split())
    if len(cleaned) <= MAX_NAME_CHARS:
        return cleaned
    suffix = PurePosixPath(cleaned).suffix[:10]
    return f"{cleaned[: MAX_NAME_CHARS - len(suffix)]}{suffix}"


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


class FileService:
    """Files of one user at a time; ``user_id`` is always part of the question."""

    def __init__(self, config: FilesConfig, blobs: BlobStore, index: FileIndex) -> None:
        self.config = config
        self._blobs = blobs
        self._index = index

    async def upload(
        self, user_id: int, thread_id: str, name: str, data: bytes
    ) -> StoredFile:
        """Check, read, store and index a file.

        Raises:
            FileRejectedError: If the file breaks a limit or cannot be read.
        """
        name = safe_name(name)
        if len(data) > self.config.max_file_bytes:
            raise FileRejectedError("file_too_large", "The file is too large")
        kind = detect_kind(name, data)
        await self._check_count(user_id, thread_id)
        pages = await read_pages(
            kind,
            data,
            max_chars=self.config.max_text_chars,
            timeout_s=self.config.extraction_timeout_s,
        )
        now = _now()
        row = FileEntity(
            id=uuid.uuid4(),
            user_id=user_id,
            thread_id=thread_id,
            name=name,
            media_type=kind.media_type,
            size=len(data),
            page_count=len(pages),
            char_count=sum(len(page.text.strip()) for page in pages),
            pages=json.dumps(pages),
            sent=False,
            created_at=now,
            expires_at=now + dt.timedelta(days=self.config.retention_days),
        )
        # The row comes first, so cleanup finds whatever a crash leaves behind.
        async with get_asyncdb_session() as session:
            session.add(row)
            await session.flush()
            stored = StoredFile.from_row(row)
        try:
            await self._blobs.put(stored.file_id, data)
            await self._index.add(stored.file_id, list(passages(pages)))
        except Exception:
            await self._delete([stored.file_id])
            raise
        logger.info(
            "Stored file %s: type=%s size=%d pages=%d",
            stored.file_id,
            kind.name,
            stored.size,
            stored.page_count,
        )
        return stored

    async def _check_count(self, user_id: int, thread_id: str) -> None:
        files = await self._select(*self._in_thread(user_id, thread_id))
        limit = self.config.max_files_per_thread
        if (
            sum(file.sent for file in files) >= limit
            or len(files) >= limit * _UPLOADS_PER_SLOT
        ):
            raise FileRejectedError("too_many_files", "The thread has too many files")

    async def read(
        self, user_id: int, file_id: UUID
    ) -> tuple[StoredFile, bytes] | None:
        """A file with its content, or ``None`` if the user has no such file."""
        files = await self._select(
            FileEntity.id == file_id, FileEntity.user_id == user_id
        )
        data = await self._blobs.read(file_id) if files else None
        return None if data is None else (files[0], data)

    async def pages(self, user_id: int, file_id: UUID) -> list[Page]:
        """The text of a file; empty if there is none."""
        query = select(FileEntity.pages).where(
            FileEntity.id == file_id, FileEntity.user_id == user_id
        )
        async with get_asyncdb_session() as session:
            stored = await session.scalar(query)
        return [Page(*page) for page in json.loads(stored or "[]")]

    async def send(
        self, user_id: int, thread_id: str, file_ids: Collection[UUID]
    ) -> None:
        """Note that a message of the thread refers to these files.

        Raises:
            FileRejectedError: If the thread then has too many files.
        """
        if not file_ids:
            return
        files = await self.in_thread(user_id, thread_id)
        together = {file.file_id for file in files} | set(file_ids)
        if len(together) > self.config.max_files_per_thread:
            raise FileRejectedError("too_many_files", "The thread has too many files")
        async with get_asyncdb_session() as session:
            await session.execute(
                update(FileEntity)
                .where(
                    FileEntity.id.in_(file_ids),
                    FileEntity.user_id == user_id,
                    FileEntity.sent.is_(False),
                )
                .values(sent=True, thread_id=thread_id)
            )

    async def in_thread(self, user_id: int, thread_id: str) -> list[StoredFile]:
        """The files sent in a thread, newest first."""
        return await self._select(
            *self._in_thread(user_id, thread_id), FileEntity.sent.is_(True)
        )

    async def search(
        self, user_id: int, thread_id: str, query: str, *, limit: int
    ) -> list[SearchHit]:
        return await self._index.search(user_id, thread_id, query, limit=limit)

    def embed_waiting(self) -> None:
        """Continue with files that wait for the pace of the embedding model."""
        self._index.embed_waiting()

    async def delete(self, user_id: int, file_id: UUID) -> bool:
        """Delete a file of the user; ``False`` if there is none."""
        return bool(
            await self._delete_where(
                FileEntity.id == file_id, FileEntity.user_id == user_id
            )
        )

    async def delete_thread(self, user_id: int, thread_id: str) -> int:
        """Delete all files of a thread."""
        return await self._delete_where(*self._in_thread(user_id, thread_id))

    async def keep_only(
        self, user_id: int, thread_id: str, file_ids: Collection[UUID]
    ) -> int:
        """Delete sent files that no message refers to any more.

        Uploads that still wait in the composer stay.
        """
        return await self._delete_where(
            *self._in_thread(user_id, thread_id),
            FileEntity.sent.is_(True),
            FileEntity.id.not_in(file_ids),
        )

    async def newest_files(self, limit: int) -> list[StoredFile]:
        """Files of all users, newest first. For administrators only."""
        return await self._select(limit=limit)

    async def delete_any(self, file_id: UUID) -> bool:
        """Delete a file of any user. For administrators only."""
        return bool(await self._delete_where(FileEntity.id == file_id))

    async def delete_expired(self) -> int:
        """Delete files past their retention and uploads that were never sent."""
        now = _now()
        return await self._delete_where(
            or_(
                FileEntity.expires_at < now,
                FileEntity.sent.is_(False)
                & (FileEntity.created_at < now - UNSENT_LIFETIME),
            )
        )

    @staticmethod
    def _in_thread(user_id: int, thread_id: str) -> tuple[Condition, ...]:
        return FileEntity.user_id == user_id, FileEntity.thread_id == thread_id

    @staticmethod
    async def _select(
        *conditions: Condition, limit: int | None = None
    ) -> list[StoredFile]:
        query: Any = select(FileEntity).where(*conditions)
        newest_first = query.order_by(FileEntity.created_at.desc()).limit(limit)
        async with get_asyncdb_session() as session:
            return [
                StoredFile.from_row(row) for row in await session.scalars(newest_first)
            ]

    async def _delete_where(self, *conditions: Condition) -> int:
        async with get_asyncdb_session() as session:
            found = await session.scalars(select(FileEntity.id).where(*conditions))
            file_ids = list(found)
        await self._delete(file_ids)
        return len(file_ids)

    async def _delete(self, file_ids: Collection[UUID]) -> None:
        if not file_ids:
            return
        # The rows go last: they are the only way to find the blobs.
        await self._blobs.delete(file_ids)
        async with get_asyncdb_session() as session:
            await session.execute(delete(FileEntity).where(FileEntity.id.in_(file_ids)))
        logger.info("Deleted %d files", len(file_ids))
