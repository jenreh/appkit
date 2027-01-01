"""Connects the packages of the app with the server that runs it."""

from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager
from typing import Final

from fastapi import APIRouter

from appkit_apps import AppContext
from appkit_assistant.configuration import AssistantPaths
from appkit_assistant.files.cleanup import ExpiredFilesCleanup
from appkit_assistant.setup import assistant_files, create_assistant_router
from appkit_commons.registry import service_registry
from appkit_commons.scheduler import ScheduledService
from appkit_copilotkit.backend.runtime import (
    agent_registry,
    conversation_store,
    create_copilotkit_router,
    register_configured_agents,
)
from appkit_copilotkit.configuration import CopilotKitConfig
from appkit_copilotkit_demo.setup import register_demo_agents
from appkit_demo.configuration import AppkitConfig
from appkit_demo.images import style_previews
from appkit_demo.roles import use_own_role_names
from appkit_imagecreator.backend.generator_registry import generator_registry
from appkit_imagecreator.backend.image_api import create_image_router
from appkit_imagecreator.backend.services.image_cleanup_service import (
    ImageCleanupService,
)
from appkit_imagecreator.configuration import ImageCreatorPaths

ASSISTANT: Final = "/assistant"
IMAGES: Final = "/images"
MCP_CALLBACK: Final = "/assistant/mcp/callback"


def prepare_packages(context: AppContext) -> None:
    """Tell the packages their paths and role names, before their states load."""
    use_own_role_names()
    copilotkit = _copilotkit_config(context)
    prefix = context.api_route(_below_api(copilotkit))
    for instance in (
        AssistantPaths(
            api=context.api_route(ASSISTANT), mcp_callback=context.route(MCP_CALLBACK)
        ),
        ImageCreatorPaths(api=context.api_route(IMAGES), styles=style_previews()),
        copilotkit.model_copy(update={"prefix": prefix}),
    ):
        service_registry().register(instance)


def create_routers(context: AppContext) -> list[APIRouter]:
    """REST routes, relative to the API of the app."""
    routers = [create_image_router(IMAGES), create_assistant_router(prefix=ASSISTANT)]
    config = _copilotkit_config(context)
    if config.enabled:
        agents = agent_registry()
        register_configured_agents(agents, config)
        register_demo_agents(agents, config)
        routers.append(
            create_copilotkit_router(
                agents,
                prefix=_below_api(config),
                conversation_store=conversation_store(config),
            )
        )
    return routers


def create_services() -> Sequence[ScheduledService]:
    return [ExpiredFilesCleanup(assistant_files()), ImageCleanupService()]


@asynccontextmanager
async def image_generators() -> AsyncGenerator[None]:

    await generator_registry.initialize()
    yield


def _copilotkit_config(context: AppContext) -> CopilotKitConfig:
    # A build has no settings.
    if context.settings is None:
        return CopilotKitConfig()
    return context.settings_as(AppkitConfig).copilotkit or CopilotKitConfig()


def _below_api(config: CopilotKitConfig) -> str:
    """The configured prefix without ``/api``, which the server adds."""
    return config.prefix.removeprefix("/api")
