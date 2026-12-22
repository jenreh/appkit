"""The search in a real Postgres; skipped without one."""

import asyncio
from collections.abc import Sequence
from typing import Any

import pytest
from pydantic_ai import Embedder
from pydantic_ai.embeddings import TestEmbeddingModel
from sqlalchemy import select

from appkit_commons.database.session import get_asyncdb_session
from appkit_copilotkit_assistant.configuration import FilesConfig
from appkit_copilotkit_assistant.files.blob_store import DatabaseBlobStore
from appkit_copilotkit_assistant.files.cleanup import ExpiredFilesCleanup
from appkit_copilotkit_assistant.files.entities import FileChunkEntity
from appkit_copilotkit_assistant.files.index import EmbeddingModel, FileIndex
from appkit_copilotkit_assistant.files.pace import Pace
from appkit_copilotkit_assistant.files.service import FileService

pytestmark = pytest.mark.usefixtures("postgres")

THREAD = "thread-1"


class Meaning:
    """Knows two topics: animals and everything else."""

    def __init__(self, *, broken: bool = False) -> None:
        self.broken = broken

    async def _embed(self, texts: Sequence[str]) -> Any:
        if self.broken:
            raise ConnectionError
        animals = ("hund", "katze", "tier")
        vectors = [
            [1.0, 0.0] if any(a in t.lower() for a in animals) else [0.0, 1.0]
            for t in texts
        ]
        return type("Result", (), {"embeddings": vectors})()

    async def embed_query(self, query: str) -> Any:
        return await self._embed([query])

    async def embed_documents(self, documents: Sequence[str]) -> Any:
        return await self._embed(documents)


def by_meaning(name: str = "m", *, broken: bool = False) -> EmbeddingModel:
    return EmbeddingModel(name, Meaning(broken=broken))


def service(embedding: EmbeddingModel | None = None) -> FileService:
    return FileService(FilesConfig(), DatabaseBlobStore(), FileIndex(embedding))


async def add(
    files: FileService, name: str, text: str, *, user_id: int = 1, thread: str = THREAD
) -> None:
    file = await files.upload(user_id, thread, name, text.encode())
    await files.send(user_id, thread, [file.file_id])


async def found(files: FileService, query: str) -> list[str]:
    hits = await files.search(1, THREAD, query, limit=5)
    return [hit.file_name for hit in hits]


async def test_words_are_found_in_german_and_english() -> None:
    files = service()
    await add(files, "de.txt", "Die Verträge wurden gekündigt.")
    await add(files, "en.txt", "The contracts were cancelled.")
    assert await found(files, "Wann endet der Vertrag?") == ["de.txt"]
    assert await found(files, "contract") == ["en.txt"]
    assert await found(files, "' & | ! :*") == []


async def test_only_own_sent_files_of_the_thread_are_searched() -> None:
    files = service(by_meaning())
    await add(files, "other-user.txt", "Hund", user_id=2)
    await add(files, "other-thread.txt", "Hund", thread="thread-2")
    await files.upload(1, THREAD, "unsent.txt", b"Hund")
    assert await found(files, "Hund") == []


async def test_meaning_finds_what_words_miss() -> None:
    files = service(by_meaning())
    await add(files, "cats.txt", "Die Katze schläft.")
    await add(files, "tax.txt", "Die Steuer steigt.")
    assert (await found(files, "Tier"))[0] == "cats.txt"
    [cats, _] = sorted(await files.in_thread(1, THREAD), key=lambda f: f.name)
    assert cats.searchable_by_meaning


async def test_a_broken_embedding_model_leaves_the_words() -> None:
    files = service(by_meaning(broken=True))
    await add(files, "cats.txt", "Die Katze schläft.")
    assert await found(files, "Katze") == ["cats.txt"]
    [file] = await files.in_thread(1, THREAD)
    assert not file.searchable_by_meaning


async def test_reindex_moves_files_to_the_current_model() -> None:
    old = service(by_meaning("old"))
    await add(old, "cats.txt", "Die Katze schläft.")
    new = by_meaning("new")
    # Vectors of the old model are not compared.
    assert await found(service(new), "Tier") == []
    assert await FileIndex(new).reindex() == 1
    assert await FileIndex(new).reindex() == 0
    assert await found(service(new), "Tier") == ["cats.txt"]
    with pytest.raises(RuntimeError):
        await FileIndex(by_meaning("newer", broken=True)).reindex()
    assert await FileIndex().reindex() == 1
    assert await found(service(), "Katze") == ["cats.txt"]


async def test_the_embedder_of_pydantic_ai_fits() -> None:
    files = service(EmbeddingModel("test", Embedder(TestEmbeddingModel())))
    await add(files, "a.txt", "Satz. " * 40_000)
    assert await found(files, "irgendwas")
    async with get_asyncdb_session() as session:
        vectors = await session.scalars(select(FileChunkEntity.embedding))
        assert all(len(vector) == 8 for vector in vectors)
    assert await files.delete_thread(1, THREAD) == 1
    async with get_asyncdb_session() as session:
        assert await session.scalar(select(FileChunkEntity.id)) is None


LONG = "Die Katze schläft. " * 400
"""More passages than ``paced`` lets through at once."""


class Limited(Meaning):
    """Refuses more texts than the limit, and the first ``refusals`` calls."""

    def __init__(self, limit: int, refusals: int = 0) -> None:
        super().__init__()
        self.limit = limit
        self.refusals = refusals
        self.batches: list[int] = []

    async def embed_documents(self, documents: Sequence[str]) -> Any:
        self.batches.append(len(documents))
        if self.refusals or len(documents) > self.limit:
            self.refusals -= 1
            raise ConnectionError("429")
        return await self._embed(documents)


def paced(embedder: Limited) -> FileIndex:
    pace = Pace(embedder.limit, window_s=0.05)
    return FileIndex(EmbeddingModel("m", embedder, pace))


async def _by_meaning_later(files: FileService) -> bool:
    for _ in range(100):
        stored = await files.in_thread(1, THREAD)
        if stored and all(file.searchable_by_meaning for file in stored):
            return True
        await asyncio.sleep(0.05)
    return False


async def test_a_long_file_is_found_by_words_until_it_has_vectors() -> None:
    embedder = Limited(3)
    files = FileService(FilesConfig(), DatabaseBlobStore(), paced(embedder))
    await add(files, "long.txt", LONG)
    [file] = await files.in_thread(1, THREAD)
    assert not file.searchable_by_meaning
    assert await found(files, "Katze")
    assert await _by_meaning_later(files)
    assert await found(files, "Tier")
    assert len(embedder.batches) > 1
    assert max(embedder.batches) <= 3


async def test_a_short_file_does_not_wait() -> None:
    files = FileService(FilesConfig(), DatabaseBlobStore(), paced(Limited(3)))
    await add(files, "cats.txt", "Die Katze schläft.")
    [file] = await files.in_thread(1, THREAD)
    assert file.searchable_by_meaning


async def test_a_refused_batch_is_tried_again() -> None:
    files = FileService(FilesConfig(), DatabaseBlobStore(), paced(Limited(3, 2)))
    await add(files, "long.txt", LONG)
    assert await _by_meaning_later(files)


async def test_a_file_deleted_meanwhile_stays_deleted() -> None:
    index = paced(Limited(3))
    files = FileService(FilesConfig(), DatabaseBlobStore(), index)
    await add(files, "long.txt", LONG)
    await add(files, "long2.txt", LONG)
    await files.delete_thread(1, THREAD)
    await index.idle()
    async with get_asyncdb_session() as session:
        assert await session.scalar(select(FileChunkEntity.id)) is None
    await add(files, "cats.txt", LONG)
    assert await _by_meaning_later(files)


async def test_cleanup_continues_what_a_restart_interrupted() -> None:
    await add(service(), "long.txt", LONG)
    files = FileService(FilesConfig(), DatabaseBlobStore(), paced(Limited(3)))
    await ExpiredFilesCleanup(files).execute()
    assert await _by_meaning_later(files)


async def test_two_processes_do_not_store_passages_twice() -> None:
    await add(service(), "long.txt", LONG)
    async with get_asyncdb_session() as session:
        before = len(list(await session.scalars(select(FileChunkEntity.id))))
    await asyncio.gather(*(paced(Limited(3)).reindex() for _ in range(3)))
    async with get_asyncdb_session() as session:
        assert len(list(await session.scalars(select(FileChunkEntity.id)))) == before
