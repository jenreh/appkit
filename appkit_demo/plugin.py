"""The plugin object for appkit-host. Its functions import settings and pages."""

from collections.abc import Sequence
from importlib.metadata import version

from fastapi import APIRouter

from appkit_apps import AppContext, AppPlugin, Page
from appkit_apps.plugin import Lifespan
from appkit_commons.scheduler import ScheduledService
from appkit_demo.configuration import AppkitConfig
from appkit_demo.roles import ACCESS_ROLE, role_definitions


def _pages(context: AppContext) -> Sequence[Page]:
    # The server asks for the pages first. All other modules rely on this.
    from appkit_demo.setup import prepare_packages

    prepare_packages(context)
    from appkit_demo.pages import create_pages

    return create_pages()


def _stylesheets(_context: AppContext) -> Sequence[str]:
    from appkit_copilotkit_demo.pages import STYLESHEET

    return [STYLESHEET]


def _routers(context: AppContext) -> Sequence[APIRouter]:
    from appkit_demo.setup import create_routers

    return create_routers(context)


def _lifespans(_context: AppContext) -> Sequence[Lifespan]:
    from appkit_demo.setup import image_generators

    return [image_generators]


def _services(_context: AppContext) -> Sequence[ScheduledService]:
    from appkit_demo.setup import create_services

    return create_services()


plugin = AppPlugin(
    slug="appkit",
    name="AppKit",
    description="Assistent, Bildgenerator und CopilotKit-Beispiele",
    icon="sparkles",
    favicon="appkit_demo:favicon.png",
    version=version("appkit"),
    contract_version=1,
    packages=(
        "appkit_demo",
        "appkit_assistant",
        "appkit_copilotkit",
        "appkit_copilotkit_demo",
        "appkit_imagecreator",
    ),
    access_role=ACCESS_ROLE.name,
    roles=role_definitions(),
    config_model=AppkitConfig,
    migrations="appkit_demo:migrations",
    postgres_extensions=("vector",),
    pages=_pages,
    routers=_routers,
    lifespans=_lifespans,
    services=_services,
    stylesheets=_stylesheets,
)
