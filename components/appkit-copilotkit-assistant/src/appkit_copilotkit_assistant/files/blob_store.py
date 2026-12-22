"""Where the contents of files live."""

import asyncio
import base64
from collections.abc import Collection
from typing import Protocol
from uuid import UUID

from cryptography.fernet import Fernet
from sqlalchemy import delete, select

from appkit_commons.database.entities import get_cipher_key
from appkit_commons.database.session import get_asyncdb_session
from appkit_copilotkit_assistant.files.entities import FileBlobEntity


class BlobStore(Protocol):
    """Keeps bytes by file id. Every blob belongs to a row of ``FileEntity``."""

    async def put(self, file_id: UUID, data: bytes) -> None: ...

    async def read(self, file_id: UUID) -> bytes | None: ...

    async def delete(self, file_ids: Collection[UUID]) -> None:
        """Forget the blobs; unknown ids are no error."""
        ...


def _encrypt(data: bytes) -> bytes:
    # Without its base64 form, the token needs a quarter less space.
    return base64.urlsafe_b64decode(Fernet(get_cipher_key()).encrypt(data))


def _decrypt(token: bytes) -> bytes:
    return Fernet(get_cipher_key()).decrypt(base64.urlsafe_b64encode(token))


class DatabaseBlobStore:
    """Encrypted bytes in the app's database."""

    async def put(self, file_id: UUID, data: bytes) -> None:
        token = await asyncio.to_thread(_encrypt, data)
        async with get_asyncdb_session() as session:
            session.add(FileBlobEntity(file_id=file_id, data=token))

    async def read(self, file_id: UUID) -> bytes | None:
        query = select(FileBlobEntity.data).where(FileBlobEntity.file_id == file_id)
        async with get_asyncdb_session() as session:
            token = await session.scalar(query)
        return None if token is None else await asyncio.to_thread(_decrypt, token)

    async def delete(self, file_ids: Collection[UUID]) -> None:
        async with get_asyncdb_session() as session:
            await session.execute(
                delete(FileBlobEntity).where(FileBlobEntity.file_id.in_(file_ids))
            )
