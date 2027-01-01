"""Wiring: one router and the services that routes and pages share."""

import logging
from typing import Final

from fastapi import APIRouter
from pydantic_ai.conversation_store import ConversationStore

from appkit_assistant.chat.agent import assistant_agent
from appkit_assistant.chat.providers.embedding import embedding_model
from appkit_assistant.chat.threads import AssistantThreads
from appkit_assistant.chat.usage import UsageHook
from appkit_assistant.configuration import AssistantPaths, FilesConfig, files_config
from appkit_assistant.files.api import create_files_router
from appkit_assistant.files.blob_store import BlobStore, DatabaseBlobStore
from appkit_assistant.files.index import FileIndex
from appkit_assistant.files.service import FileService
from appkit_assistant.roles import ASSISTANT_USER_ROLE
from appkit_commons.registry import service_registry
from appkit_copilotkit.backend.runtime import (
    AgentRegistry,
    ThreadActivity,
    conversation_store,
    create_copilotkit_router,
)
from appkit_copilotkit.configuration import copilotkit_config

logger = logging.getLogger(__name__)

DEFAULT_PREFIX: Final = AssistantPaths().api
CHAT_PREFIX: Final = f"{DEFAULT_PREFIX}/chat"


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
    store = conversation_store(copilotkit_config())
    if store is None:
        raise RuntimeError("The assistant needs app.copilotkit.conversation_store")
    return store


def create_assistant_router(
    *,
    store: ConversationStore | None = None,
    blobs: BlobStore | None = None,
    usage_hook: UsageHook | None = None,
    prefix: str = DEFAULT_PREFIX,
) -> APIRouter:
    """All REST routes of the assistant.

    Args:
        store: Keeps the threads; defaults to the one ``app.copilotkit``
            configures.
        blobs: Keeps the contents of files; defaults to the app's database.
        usage_hook: Called after each run of a model with tracking enabled.
        prefix: Where the routes start. If the browser calls them at another
            path, register ``AssistantPaths`` too.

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
    agents = AgentRegistry()
    agents.register(assistant_agent(threads, files, usage_hook=usage_hook))
    router = APIRouter()
    router.include_router(create_files_router(files, prefix=f"{prefix}/files"))
    router.include_router(
        create_copilotkit_router(
            agents,
            prefix=f"{prefix}/chat",
            conversation_store=store,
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
