"""Search passages by words (Postgres full text) and by meaning (pgvector)."""

import asyncio
import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from itertools import batched
from typing import Any, Final
from uuid import UUID

from pydantic_ai import Embedder
from sqlalchemy import (
    ColumnElement,
    Select,
    Text,
    bindparam,
    cast,
    delete,
    func,
    insert,
    or_,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import REGCONFIG, TSQUERY, TSVECTOR

from appkit_commons.database.session import get_asyncdb_session
from appkit_copilotkit_assistant.files.chunking import Passage
from appkit_copilotkit_assistant.files.entities import (
    FileChunkEntity,
    FileEntity,
    Vector,
)
from appkit_copilotkit_assistant.files.pace import Pace

logger = logging.getLogger(__name__)

LANGUAGES: Final = ("german", "english")
_CANDIDATES: Final = 30
_RANK_OFFSET: Final = 60
"""Usual constant of reciprocal rank fusion."""
_EMBED_BATCH: Final = 100
_EMBED_PARALLEL: Final = 4
_PACED_TRIES: Final = 3
"""Other processes and searches use up the same limit."""


@dataclass(frozen=True)
class SearchHit:
    file_id: UUID
    file_name: str
    page: int
    title: str
    text: str


@dataclass(frozen=True)
class EmbeddingModel:
    """The embedder and the name its vectors are stored under."""

    name: str
    embedder: Embedder
    pace: Pace | None = None
    """Limits the texts per minute; ``None`` for no limit."""


def fuse_rankings(rankings: Iterable[Sequence[int]], limit: int) -> list[int]:
    """Merge rankings of ids by reciprocal rank fusion, best first."""
    scores: dict[int, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking):
            scores[item] = scores.get(item, 0) + 1 / (_RANK_OFFSET + rank)
    return sorted(scores, key=lambda item: scores[item], reverse=True)[:limit]


def _all_languages(parts: Iterable[ColumnElement[Any]]) -> ColumnElement[Any]:
    first, *others = parts
    for other in others:
        first = first.op("||")(other)
    return first


def _words(text: ColumnElement[str]) -> ColumnElement[Any]:
    return _all_languages(
        func.to_tsvector(cast(language, REGCONFIG), text, type_=TSVECTOR)
        for language in LANGUAGES
    )


def _any_word(query: str) -> ColumnElement[Any]:
    """Matches passages with at least one word of ``query``.

    Postgres wants all words by default, which a question rarely fulfils.
    """
    return _all_languages(
        cast(
            func.replace(
                cast(func.plainto_tsquery(cast(language, REGCONFIG), query), Text),
                "&",
                "|",
            ),
            TSQUERY,
        )
        for language in LANGUAGES
    )


class FileIndex:
    """The searchable passages of all files. Needs Postgres with pgvector."""

    def __init__(self, embedding: EmbeddingModel | None = None) -> None:
        self._embedding = embedding
        self._waiting = False
        self._worker: asyncio.Task[None] | None = None

    async def add(self, file_id: UUID, passages: Sequence[Passage]) -> None:
        """Make a file searchable, by words only if the embedding fails.

        A file that exceeds the pace gets its vectors later.
        """
        pace = self._embedding.pace if self._embedding else None
        fits = pace is None or pace.try_take(len(passages))
        vectors = await self._embed(passages) if fits else None
        await self._store(file_id, passages, vectors)
        if passages and vectors is None:
            self.embed_waiting()

    def embed_waiting(self) -> None:
        """Give files without vectors theirs, in the background.

        Does nothing for a model without a pace.
        """
        if self._embedding is None or self._embedding.pace is None:
            return
        self._waiting = True
        if self._worker is None or self._worker.done():
            self._worker = asyncio.create_task(self._embed_waiting())

    async def idle(self) -> None:
        """Wait until the background work is done."""
        if self._worker is not None:
            await self._worker

    async def _embed_waiting(self) -> None:
        # A file that is added meanwhile sets the flag again.
        while self._waiting:
            self._waiting = False
            try:
                await self.reindex()
            except Exception:
                logger.exception("Files are still searched by words only")

    async def search(
        self, user_id: int, thread_id: str, query: str, *, limit: int
    ) -> list[SearchHit]:
        """The best passages among the files that were sent in a thread."""
        chunk, file = FileChunkEntity, FileEntity
        in_thread = (
            select(chunk.id)
            .join(file, file.id == chunk.file_id)
            .where(file.user_id == user_id, file.thread_id == thread_id, file.sent)
            .limit(_CANDIDATES)
        )
        words = _any_word(query)
        rankings = [
            in_thread.where(chunk.tsv.op("@@")(words)).order_by(
                func.ts_rank(chunk.tsv, words).desc()
            )
        ]
        by_meaning = await self._by_meaning(in_thread, query)
        if by_meaning is not None:
            rankings.append(by_meaning)

        async with get_asyncdb_session() as session:
            ranked = [list(await session.scalars(ranking)) for ranking in rankings]
            best = fuse_rankings(ranked, limit)
            rows = await session.execute(
                select(chunk, file.name)
                .join(file, file.id == chunk.file_id)
                .where(chunk.id.in_(best))
            )
            hits = {
                row.id: SearchHit(row.file_id, name, row.page, row.title, row.text)
                for row, name in rows
            }
        return [hits[chunk_id] for chunk_id in best if chunk_id in hits]

    async def reindex(self) -> int:
        """Give all files vectors of the current model.

        Returns:
            How many files changed.
        """
        model = self._embedding.name if self._embedding else None
        file, chunk = FileEntity, FileChunkEntity
        outdated = select(file.id).where(
            file.embedding_model.is_not(None)
            if model is None
            else or_(file.embedding_model.is_(None), file.embedding_model != model),
            file.id.in_(select(chunk.file_id)),
        )
        async with get_asyncdb_session() as session:
            file_ids = list(await session.scalars(outdated))
        for file_id in file_ids:
            async with get_asyncdb_session() as session:
                rows = await session.scalars(
                    select(chunk).where(chunk.file_id == file_id).order_by(chunk.id)
                )
                passages = [Passage(row.page, row.text, row.title) for row in rows]
            vectors = await self._embed_in_pace(passages)
            if vectors is None and model is not None:
                raise RuntimeError("The embedding model does not answer")
            await self._store(file_id, passages, vectors)
        return len(file_ids)

    async def _by_meaning(
        self, in_thread: Select[tuple[int]], query: str
    ) -> Select[tuple[int]] | None:
        if self._embedding is None:
            return None
        try:
            result = await self._embedding.embedder.embed_query(query)
        except Exception:
            logger.exception("Embedding a search failed; searching by words only")
            return None
        vector = cast(list(result.embeddings[0]), Vector())
        # Vectors of another model cannot be compared.
        return in_thread.where(
            FileEntity.embedding_model == self._embedding.name
        ).order_by(FileChunkEntity.embedding.op("<=>")(vector))

    async def _embed_in_pace(
        self, passages: Sequence[Passage]
    ) -> list[list[float]] | None:
        pace = self._embedding.pace if self._embedding else None
        if pace is None:
            return await self._embed(passages)
        vectors: list[list[float]] = []
        for batch in batched(passages, pace.limit, strict=False):
            for _ in range(_PACED_TRIES):
                await pace.take(len(batch))
                embedded = await self._embed(batch)
                if embedded is not None:
                    vectors += embedded
                    break
            else:
                return None
        return vectors

    async def _embed(self, passages: Sequence[Passage]) -> list[list[float]] | None:
        if self._embedding is None or not passages:
            return None
        embedder = self._embedding.embedder
        slots = asyncio.Semaphore(_EMBED_PARALLEL)

        async def embed(batch: Sequence[Passage]) -> list[list[float]]:
            async with slots:
                result = await embedder.embed_documents([p.text for p in batch])
            return [list(vector) for vector in result.embeddings]

        try:
            async with asyncio.TaskGroup() as group:
                tasks = [
                    group.create_task(embed(batch))
                    for batch in batched(passages, _EMBED_BATCH, strict=False)
                ]
        except ExceptionGroup:
            logger.exception("Embedding passages failed")
            return None
        return [vector for task in tasks for vector in task.result()]

    async def _store(
        self,
        file_id: UUID,
        passages: Sequence[Passage],
        vectors: list[list[float]] | None,
    ) -> None:
        model = self._embedding.name if self._embedding and vectors else None
        rows = [
            {
                "file_id": file_id,
                "page": passage.page,
                "title": passage.title,
                "text": passage.text,
                "plain": f"{passage.title} {passage.text}",
                "embedding": vectors[number] if vectors else None,
            }
            for number, passage in enumerate(passages)
        ]
        async with get_asyncdb_session() as session:
            # Another process may index the same file, or its user delete it.
            locked = select(FileEntity.id).where(FileEntity.id == file_id)
            if await session.scalar(locked.with_for_update()) is None:
                return
            await session.execute(
                delete(FileChunkEntity).where(FileChunkEntity.file_id == file_id)
            )
            if rows:
                connection = await session.connection()
                await connection.execute(
                    insert(FileChunkEntity).values(tsv=_words(bindparam("plain"))), rows
                )
            await session.execute(
                update(FileEntity)
                .where(FileEntity.id == file_id)
                .values(embedding_model=model)
            )
