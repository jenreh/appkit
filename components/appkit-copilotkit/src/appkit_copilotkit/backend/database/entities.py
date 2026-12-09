"""Tables of the database-backed conversation store.

A conversation is a record pointing at the newest entry of its history; each
entry holds one message and points at the entry before it. Forks share
entries, so an entry belongs to no single conversation. Message contents,
titles, metadata and pending tool requests are encrypted at rest.
"""

import datetime as dt
from typing import Any

from sqlalchemy import JSON, DateTime, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from appkit_commons.database.entities import Base, EncryptedString

ID_LENGTH = 64
CONVERSATION_ID_LENGTH = 255
SCOPE_LENGTH = 255


class ConversationEntryEntity(Base):
    """One message in a conversation's log."""

    __tablename__ = "copilotkit_conversation_entries"

    id: Mapped[str] = mapped_column(String(ID_LENGTH), primary_key=True)
    parent_id: Mapped[str | None] = mapped_column(
        String(ID_LENGTH),
        ForeignKey("copilotkit_conversation_entries.id"),
        nullable=True,
        index=True,
    )
    kind: Mapped[str] = mapped_column(String(32), nullable=False, default="message")
    message: Mapped[str] = mapped_column(EncryptedString, nullable=False)
    """The message as pydantic-ai JSON."""
    created: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class ConversationRecordEntity(Base):
    """Where a conversation's history ends, and what it carries besides it."""

    __tablename__ = "copilotkit_conversations"
    __table_args__ = (
        Index("ix_copilotkit_conversations_scope_updated", "scope", "updated_at"),
    )

    conversation_id: Mapped[str] = mapped_column(
        String(CONVERSATION_ID_LENGTH), primary_key=True
    )
    head_id: Mapped[str | None] = mapped_column(
        String(ID_LENGTH),
        ForeignKey("copilotkit_conversation_entries.id"),
        nullable=True,
    )
    scope: Mapped[str | None] = mapped_column(String(SCOPE_LENGTH), nullable=True)
    revision: Mapped[str] = mapped_column(String(ID_LENGTH), nullable=False)
    usage: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    deferred_tool_requests: Mapped[str | None] = mapped_column(
        EncryptedString, nullable=True
    )
    forked_from: Mapped[str | None] = mapped_column(
        String(CONVERSATION_ID_LENGTH), nullable=True
    )
    forked_at: Mapped[str | None] = mapped_column(String(ID_LENGTH), nullable=True)
    title: Mapped[str | None] = mapped_column(EncryptedString, nullable=True)
    meta: Mapped[str | None] = mapped_column("metadata", EncryptedString, nullable=True)
    """The conversation's metadata as JSON (``metadata`` is reserved on models)."""
    branches: Mapped[list[str]] = mapped_column(JSON, nullable=False)
    updated_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    format_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
