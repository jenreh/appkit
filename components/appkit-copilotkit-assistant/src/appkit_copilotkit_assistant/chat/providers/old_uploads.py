"""Files that chats before 2.0 uploaded to OpenAI.

They don't expire there. The vector stores they were in do, so only the files
have to be deleted.
"""

import logging
from dataclasses import dataclass
from itertools import groupby

from openai import APIError, AsyncOpenAI, NotFoundError
from sqlalchemy import delete, select

from appkit_assistant.backend.database.models import AssistantFileUpload
from appkit_assistant.backend.database.repositories import ai_model_repo
from appkit_commons.database.session import get_asyncdb_session
from appkit_copilotkit_assistant.chat.models import ChatModel
from appkit_copilotkit_assistant.chat.providers.openai import openai_client

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class UploadsReport:
    deleted: int = 0
    failed: int = 0
    """Still listed, so another run tries them again."""


async def delete_old_uploads(*, dry_run: bool = False) -> UploadsReport:
    """Delete each file with the key of the model it was uploaded for."""
    async with get_asyncdb_session() as session:
        query = select(
            AssistantFileUpload.ai_model,
            AssistantFileUpload.id,
            AssistantFileUpload.openai_file_id,
        ).order_by(AssistantFileUpload.ai_model, AssistantFileUpload.id)
        rows = (await session.execute(query)).tuples().all()
    deleted = 0
    for model_id, uploads in groupby(rows, key=lambda row: row[0]):
        client = await _client_of(model_id)
        if client is None:
            logger.warning("Model %r has no key: its files stay", model_id)
            continue
        async with client:
            for _, row_id, file_id in uploads:
                deleted += dry_run or await _delete(client, row_id, file_id)
    return UploadsReport(deleted=deleted, failed=len(rows) - deleted)


async def _client_of(model_id: str) -> AsyncOpenAI | None:
    async with get_asyncdb_session() as session:
        row = await ai_model_repo.find_by_model_id(session, model_id)
        return openai_client(ChatModel.from_row(row)) if row and row.api_key else None


async def _delete(client: AsyncOpenAI, row_id: int, file_id: str) -> bool:
    try:
        await client.files.delete(file_id)
    except NotFoundError:
        logger.debug("File %s was gone already", file_id)
    except APIError as exc:
        logger.warning("File %s not deleted: %s", file_id, type(exc).__name__)
        return False
    async with get_asyncdb_session() as session:
        await session.execute(
            delete(AssistantFileUpload).where(AssistantFileUpload.id == row_id)
        )
    return True
