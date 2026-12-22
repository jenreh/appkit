"""A pydantic-ai ``ConversationStore`` kept in the app's SQL database.

Chat threads, with the tool results that render cards, survive restarts.
Records and entries live in ``copilotkit_conversations`` and
``copilotkit_conversation_entries`` (see ``backend.database.entities``).
Every storage primitive runs in its own transaction; a revision mismatch or a
key clash raises ``ConversationConflict`` and rolls the transaction back, so a
conflicting save leaves no entries behind.

``delete`` removes the record, then the entries no other conversation (or
branch) still reaches. If that cleanup races a concurrent fork into the same
history, the entries are kept and the next delete retries them.
"""

import datetime as dt
import json
import logging
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any

from pydantic import TypeAdapter
from pydantic_ai import DeferredToolRequests
from pydantic_ai.conversation import Conversation
from pydantic_ai.conversation_store import (
    ConversationConflict,
    ConversationDetails,
    ConversationEntry,
    ConversationRecord,
    ConversationStore,
)
from pydantic_ai.messages import ModelMessage, ModelMessagesTypeAdapter
from pydantic_ai.usage import RunUsage
from sqlalchemy import Integer, Select, delete, literal_column, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from appkit_commons.database.session import get_asyncdb_session
from appkit_copilotkit.backend.database.entities import (
    ConversationEntryEntity,
    ConversationRecordEntity,
)

logger = logging.getLogger(__name__)

SessionFactory = Callable[[], AbstractAsyncContextManager[AsyncSession]]

_READ_ONLY = {"isolation_level": "AUTOCOMMIT"}
_USAGE = TypeAdapter(RunUsage)
_DEFERRED = TypeAdapter(DeferredToolRequests)

_Entry = ConversationEntryEntity
_Record = ConversationRecordEntity


class SqlConversationStore(ConversationStore):
    """Conversations in SQL through SQLAlchemy's async session.

    Args:
        session_factory: Opens a session that commits on success and rolls
            back on error. Defaults to appkit-commons' ``get_asyncdb_session``.
    """

    def __init__(self, session_factory: SessionFactory | None = None) -> None:
        self._session = session_factory or get_asyncdb_session

    async def load(
        self,
        conversation_id: str,
        *,
        limit: int | None = None,
        scope: str | None = None,
    ) -> Conversation | None:
        """Read a thread and its messages in one database session.

        A transaction would add round trips, which take most of the time when
        the database is not on the same host. Both reads see committed data
        either way, and a thread that changed in between is read again.
        """
        async with self._session() as session:
            await session.connection(execution_options=_READ_ONLY)

            @asynccontextmanager
            async def shared() -> AsyncIterator[AsyncSession]:
                # Else a thread that changed meanwhile would be read as it was.
                session.expire_all()
                yield session

            store = SqlConversationStore(shared)
            return await ConversationStore.load(
                store, conversation_id, limit=limit, scope=scope
            )

    async def read_record(self, conversation_id: str) -> ConversationRecord | None:
        async with self._session() as session:
            row = await session.get(_Record, conversation_id)
            return None if row is None else _to_record(row)

    async def read_records(
        self, *, scope: str | None = None, limit: int | None = None
    ) -> Sequence[ConversationRecord]:
        query = select(_Record).order_by(_Record.updated_at.desc())
        if scope is not None:
            query = query.where(_Record.scope == scope)
        if limit is not None:
            query = query.limit(limit)
        async with self._session() as session:
            rows = (await session.scalars(query)).all()
            return [_to_record(row) for row in rows]

    async def write_record(
        self,
        record: ConversationRecord,
        *,
        new_entries: Sequence[ConversationEntry] = (),
        expected_revision: str | None,
    ) -> None:
        conversation_id = record.conversation_id
        try:
            async with self._session() as session:
                if not await _head_known(session, record.head_id, new_entries):
                    raise ConversationConflict(conversation_id)
                session.add_all(_to_entry_row(entry) for entry in new_entries)
                await session.flush()
                if expected_revision is None:
                    session.add(_to_record_row(record))
                    await session.flush()
                else:
                    await _replace_record(session, record, expected_revision)
        except IntegrityError as exc:
            # The record exists already, or a concurrent delete released the head.
            raise ConversationConflict(conversation_id) from exc
        logger.debug(
            "Saved conversation %s with %d new entries",
            conversation_id,
            len(new_entries),
        )

    async def write_details(
        self,
        conversation_id: str,
        details: ConversationDetails,
        *,
        expected_revision: str,
        expected: ConversationDetails | None = None,
    ) -> ConversationRecord:
        async with self._session() as session:
            query = select(_Record).where(
                _Record.conversation_id == conversation_id,
                _Record.revision == expected_revision,
            )
            row = await session.scalar(query.with_for_update())
            if row is None:
                raise ConversationConflict(conversation_id)
            current = _to_record(row)
            if expected and any(
                getattr(current, key) != value for key, value in expected.items()
            ):
                raise ConversationConflict(conversation_id)
            if "title" in details:
                row.title = details["title"]
            if "metadata" in details:
                row.meta = _dump_metadata(details["metadata"])
            await session.flush()
            return _to_record(row)

    async def delete_record(
        self, conversation_id: str, *, expected_revision: str
    ) -> None:
        async with self._session() as session:
            row = await session.scalar(
                select(_Record)
                .where(
                    _Record.conversation_id == conversation_id,
                    _Record.revision == expected_revision,
                )
                .with_for_update()
            )
            if row is None:
                raise ConversationConflict(conversation_id)
            tips = _tips(row.head_id, row.branches)
            await session.delete(row)
        await self._release_entries(tips)

    async def read_entry(self, entry_id: str) -> ConversationEntry:
        async with self._session() as session:
            row = await session.get(_Entry, entry_id)
            if row is None:
                raise KeyError(entry_id)
            return _to_entry(row)

    async def read_history(
        self, head_id: str | None, *, limit: int | None = None
    ) -> list[ConversationEntry]:
        """The history up to ``head_id`` in one recursive query.

        Raises:
            KeyError: If ``head_id`` or an entry before it isn't stored.
        """
        if head_id is None or limit == 0:
            return []
        async with self._session() as session:
            rows = (await session.execute(_history_query(head_id, limit))).all()
        if not rows:
            raise KeyError(head_id)
        entries = [
            ConversationEntry(
                id=row.id, parent_id=row.parent_id, message=_load_message(row.message)
            )
            for row in reversed(rows)
        ]
        complete = entries[0].parent_id is None or len(entries) == limit
        if not complete:
            raise KeyError(entries[0].parent_id)
        return entries

    async def _release_entries(self, tips: list[str]) -> None:
        """Delete the entries ``tips`` reach that no remaining record reaches."""
        if not tips:
            return
        try:
            async with self._session() as session:
                seeds = await _remaining_tips(session)
                candidates = set(await _reachable(session, tips))
                if seeds:
                    candidates -= set(await _reachable(session, seeds))
                if candidates:
                    await session.execute(
                        delete(_Entry).where(_Entry.id.in_(candidates))
                    )
        except IntegrityError:
            logger.debug("Kept entries that a concurrent fork now uses")
            return
        logger.debug("Released %d conversation entries", len(candidates))


async def _head_known(
    session: AsyncSession, head_id: str | None, new_entries: Sequence[ConversationEntry]
) -> bool:
    if head_id is None or head_id in {entry.id for entry in new_entries}:
        return True
    return await session.get(_Entry, head_id) is not None


async def _replace_record(
    session: AsyncSession, record: ConversationRecord, expected_revision: str
) -> None:
    """Update everything but ``title`` and ``metadata``, if the revision matches."""
    values = _to_record_row(record)
    result = await session.execute(
        update(_Record)
        .where(
            _Record.conversation_id == record.conversation_id,
            _Record.revision == expected_revision,
        )
        .values(
            head_id=values.head_id,
            scope=values.scope,
            revision=values.revision,
            usage=values.usage,
            deferred_tool_requests=values.deferred_tool_requests,
            forked_from=values.forked_from,
            forked_at=values.forked_at,
            branches=values.branches,
            updated_at=values.updated_at,
            format_version=values.format_version,
        )
        .execution_options(synchronize_session=False)
    )
    if getattr(result, "rowcount", 0) != 1:
        raise ConversationConflict(record.conversation_id)


async def _remaining_tips(session: AsyncSession) -> list[str]:
    rows = (await session.execute(select(_Record.head_id, _Record.branches))).all()
    return [tip for row in rows for tip in _tips(row.head_id, row.branches)]


async def _reachable(session: AsyncSession, tips: list[str]) -> list[str]:
    """Every entry on the histories that end at ``tips``."""
    chain = (
        select(_Entry.id, _Entry.parent_id)
        .where(_Entry.id.in_(tips))
        .cte("chain", recursive=True)
    )
    parent = select(_Entry.id, _Entry.parent_id).join(
        chain, _Entry.id == chain.c.parent_id
    )
    chain = chain.union(parent)
    return list((await session.scalars(select(chain.c.id))).all())


def _history_query(head_id: str, limit: int | None) -> Select[Any]:
    """Entries from ``head_id`` back, newest first, at most ``limit`` of them."""
    chain = (
        select(
            _Entry.id,
            _Entry.parent_id,
            _Entry.message,
            literal_column("1", Integer).label("depth"),
        )
        .where(_Entry.id == head_id)
        .cte("history", recursive=True)
    )
    step = select(
        _Entry.id, _Entry.parent_id, _Entry.message, (chain.c.depth + 1)
    ).join(chain, _Entry.id == chain.c.parent_id)
    if limit is not None:
        step = step.where(chain.c.depth < limit)
    chain = chain.union_all(step)
    return select(chain.c.id, chain.c.parent_id, chain.c.message).order_by(
        chain.c.depth
    )


def _tips(head_id: str | None, branches: list[str] | None) -> list[str]:
    return [tip for tip in [head_id, *(branches or [])] if tip is not None]


def _dump_message(message: ModelMessage) -> str:
    return ModelMessagesTypeAdapter.dump_json([message]).decode()


def _load_message(data: str) -> ModelMessage:
    return ModelMessagesTypeAdapter.validate_json(data)[0]


def _dump_metadata(metadata: dict[str, Any] | None) -> str | None:
    return None if metadata is None else json.dumps(metadata)


def _aware(value: dt.datetime) -> dt.datetime:
    """SQLite drops the time zone; stored times are UTC."""
    return value if value.tzinfo is not None else value.replace(tzinfo=dt.UTC)


def _to_entry_row(entry: ConversationEntry) -> ConversationEntryEntity:
    return ConversationEntryEntity(
        id=entry.id,
        parent_id=entry.parent_id,
        kind=entry.kind,
        message=_dump_message(entry.message),
    )


def _to_entry(row: ConversationEntryEntity) -> ConversationEntry:
    return ConversationEntry(
        id=row.id, parent_id=row.parent_id, message=_load_message(row.message)
    )


def _to_record_row(record: ConversationRecord) -> ConversationRecordEntity:
    deferred = record.deferred_tool_requests
    return ConversationRecordEntity(
        conversation_id=record.conversation_id,
        head_id=record.head_id,
        scope=record.scope,
        revision=record.revision,
        usage=_USAGE.dump_python(record.usage, mode="json"),
        deferred_tool_requests=(
            None if deferred is None else _DEFERRED.dump_json(deferred).decode()
        ),
        forked_from=record.forked_from,
        forked_at=record.forked_at,
        title=record.title,
        meta=_dump_metadata(record.metadata),
        branches=list(record.branches),
        updated_at=record.updated_at,
        format_version=record.format_version,
    )


def _to_record(row: ConversationRecordEntity) -> ConversationRecord:
    deferred = row.deferred_tool_requests
    return ConversationRecord(
        conversation_id=row.conversation_id,
        head_id=row.head_id,
        usage=_USAGE.validate_python(row.usage),
        deferred_tool_requests=(
            None if deferred is None else _DEFERRED.validate_json(deferred)
        ),
        scope=row.scope,
        forked_from=row.forked_from,
        forked_at=row.forked_at,
        title=row.title,
        metadata=None if row.meta is None else json.loads(row.meta),
        branches=list(row.branches),
        revision=row.revision,
        updated_at=_aware(row.updated_at),
    )
