"""Settings of the chat component, given to the browser as plain data."""

from typing import Literal

from pydantic import BaseModel


class ChatCommand(BaseModel):
    """An entry of the menu that a ``/`` in the composer opens."""

    id: str
    label: str
    """What the user types after the ``/``."""
    description: str = ""
    group: str = ""
    """Heading above it; entries without one come first."""
    editable: bool = False


class MessageAction(BaseModel):
    """An extra button below the messages of a ``thread_chat``."""

    id: str
    label: str
    icon: Literal["download", "trash"]
    roles: list[Literal["user", "assistant"]] | None = None
    """Messages that show the button; ``None`` shows it on all."""
    confirm: str | None = None
    """Question the user has to accept first."""


class AttachmentSpec(BaseModel):
    """File upload of a ``thread_chat``.

    Each file is posted as multipart form (``file``, ``thread_id``) with the
    session cookie and an ``X-Requested-With`` header. The endpoint answers
    ``{"id", "name", "media_type"}`` or, if refused, ``{"detail": {"code"}}``. The
    message then carries only the URL ``<upload_url>/<id>``.
    """

    upload_url: str
    accept: str = "*/*"
    max_size: int = 20 * 1024 * 1024
    enabled: bool = True
