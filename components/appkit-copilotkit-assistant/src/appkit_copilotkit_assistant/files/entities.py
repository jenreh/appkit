"""Tables of the uploaded files.

Names, texts and contents are encrypted. ``tsv`` and ``embedding`` are not:
Postgres has to read them to search, so they reveal words and approximate
meaning to anyone with access to the database.
"""

import datetime as dt
import json
import uuid
from collections.abc import Callable
from typing import Any

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    Uuid,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import UserDefinedType

from appkit_commons.database.entities import Base, EncryptedString


class Vector(UserDefinedType[list[float]]):
    """pgvector's ``vector`` of any length, so another model needs no migration."""

    cache_ok = True

    def get_col_spec(self, **_: Any) -> str:
        return "vector"

    def bind_processor(self, dialect: Dialect) -> Callable[[Any], str | None]:  # noqa: ARG002
        return lambda value: None if value is None else json.dumps(list(value))

    def result_processor(
        self,
        dialect: Dialect,  # noqa: ARG002
        coltype: object,  # noqa: ARG002
    ) -> Callable[[Any], list[float] | None]:
        return lambda value: None if value is None else json.loads(value)


class FileEntity(Base):
    __tablename__ = "assistant_files"
    __table_args__ = (Index("ix_assistant_files_owner", "user_id", "thread_id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False)
    thread_id: Mapped[str] = mapped_column(String(255), nullable=False)
    name: Mapped[str] = mapped_column(EncryptedString, nullable=False)
    media_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size: Mapped[int] = mapped_column(Integer, nullable=False)
    page_count: Mapped[int] = mapped_column(Integer, nullable=False)
    char_count: Mapped[int] = mapped_column(Integer, nullable=False)
    pages: Mapped[str] = mapped_column(EncryptedString, nullable=False, deferred=True)
    """The text as JSON list of pages."""
    embedding_model: Mapped[str | None] = mapped_column(String(200), nullable=True)
    """What the vectors of its chunks were made with; ``None`` without vectors."""
    sent: Mapped[bool] = mapped_column(nullable=False, default=False)
    """Whether a message refers to it. Unsent uploads are removed after a day."""
    created_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    expires_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )


class FileBlobEntity(Base):
    __tablename__ = "assistant_file_blobs"

    file_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("assistant_files.id", ondelete="CASCADE"), primary_key=True
    )
    data: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)


class FileChunkEntity(Base):
    __tablename__ = "assistant_file_chunks"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    file_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("assistant_files.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    page: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(EncryptedString, nullable=False)
    text: Mapped[str] = mapped_column(EncryptedString, nullable=False)
    tsv: Mapped[str | None] = mapped_column(
        TSVECTOR().with_variant(Text(), "sqlite"), nullable=True
    )
    embedding: Mapped[list[float] | None] = mapped_column(Vector(), nullable=True)
