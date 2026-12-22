"""Wiring: one router and the services that routes and pages share."""

import logging
from typing import Final

from fastapi import APIRouter
from pydantic_ai.conversation_store import ConversationStore

from appkit_assistant.roles import ASSISTANT_USER_ROLE
from appkit_commons.registry import service_registry
from appkit_copilotkit.backend.runtime import conversation_store
from appkit_copilotkit.configuration import copilotkit_config
from appkit_copilotkit_assistant.chat.agent import assistant_agent
from appkit_copilotkit_assistant.chat.providers.embedding import embedding_model
from appkit_copilotkit_assistant.chat.threads import AssistantThreads
from appkit_copilotkit_assistant.chat.usage import UsageHook
from appkit_copilotkit_assistant.configuration import FilesConfig, files_config
from appkit_copilotkit_assistant.files.api import create_files_router
from appkit_copilotkit_assistant.files.blob_store import BlobStore, DatabaseBlobStore
from appkit_copilotkit_assistant.files.index import FileIndex
from appkit_copilotkit_assistant.files.service import FileService
from appkit_copilotkit_assistant.runtime import (
    ThreadActivity,
    ThreadStore,
    create_chat_router,
)

logger = logging.getLogger(__name__)

CHAT_PREFIX: Final = "/api/assistant/chat"


def file_index(config: FilesConfig) -> FileIndex:
    if config.embedding is None:
        logger.warning("No embedding model configured: files are searched by words")
        return FileIndex()
    return FileIndex(embedding_model(config.embedding))


def thread_store() -> ConversationStore:
    """The store that ``app.copilotkit`` configures.

    Raises:
        RuntimeError: If ``app.copilotkit.conversation_store`` is ``none``.
    """
    config = copilotkit_config()
    if config.conversation_store == "database":
        return ThreadStore()
    store = conversation_store(config)
    if store is None:
        raise RuntimeError("The assistant needs app.copilotkit.conversation_store")
    return store


def create_assistant_router(
    *,
    store: ConversationStore | None = None,
    blobs: BlobStore | None = None,
    usage_hook: UsageHook | None = None,
) -> APIRouter:
    """All REST routes of the assistant.

    Args:
        store: Keeps the threads; defaults to the one ``app.copilotkit``
            configures.
        blobs: Keeps the contents of files; defaults to the app's database.
        usage_hook: Called after each run of a model with tracking enabled.

    Raises:
        RuntimeError: If ``app.copilotkit.conversation_store`` is ``none``.
    """
    store = store or thread_store()
    config = files_config()
    files = FileService(config, blobs or DatabaseBlobStore(), file_index(config))
    threads = AssistantThreads(store, files)
    activity = ThreadActivity()
    service_registry().register(files)
    service_registry().register(threads)
    service_registry().register(activity)
    router = APIRouter()
    router.include_router(create_files_router(files))
    router.include_router(
        create_chat_router(
            assistant_agent(threads, files, usage_hook=usage_hook),
            store,
            prefix=CHAT_PREFIX,
            required_role=ASSISTANT_USER_ROLE.name,
            activity=activity,
        )
    )
    return router


def assistant_threads() -> AssistantThreads:
    """The threads service of the router above."""
    return service_registry().get(AssistantThreads)


def thread_activity() -> ThreadActivity:
    """Which threads the router above is answering."""
    return service_registry().get(ThreadActivity)


def assistant_files() -> FileService:
    """The file service of the router above."""
    return service_registry().get(FileService)
