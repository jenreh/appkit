"""Welcome to Reflex! This file outlines the steps to create a basic app."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import reflex as rx
from fastapi import FastAPI
from starlette.types import ASGIApp

import appkit_mantine as am
from appkit_assistant.backend.ai_model_registry import ai_model_registry
from appkit_assistant.backend.api.mcp_a2ui_api import (
    router as mcp_a2ui_router,
)
from appkit_assistant.backend.api.mcp_apps_api import (
    router as mcp_apps_router,
)
from appkit_assistant.backend.services.file_cleanup_service import FileCleanupService
from appkit_assistant.pages import mcp_oauth_callback_page  # noqa: F401
from appkit_commons.middleware import (
    ForceHTTPSMiddleware,
    SecurityHeadersMiddleware,
    trusted_proxy_hosts_from_env,
)
from appkit_commons.scheduler import PGQueuerScheduler
from appkit_copilotkit.backend.runtime import (
    agent_registry,
    conversation_store,
    create_copilotkit_router,
    register_configured_agents,
)
from appkit_copilotkit.configuration import copilotkit_config
from appkit_imagecreator.backend.generator_registry import generator_registry
from appkit_imagecreator.backend.image_api import router as image_api_router
from appkit_imagecreator.backend.services.image_cleanup_service import (
    ImageCleanupService,
)
from appkit_user.authentication import add_session_guard, install_session_filter
from appkit_user.authentication.backend.services import (
    SessionCleanupService,
)
from appkit_user.authentication.pages import (  # noqa: F401
    azure_oauth_callback_page,
    github_oauth_callback_page,
)
from appkit_user.user_management.pages import (
    create_login_page,
    create_password_reset_confirm_page,
    create_password_reset_request_page,
    create_welcome_page,
)

from app.components.navbar import app_navbar
from app.components.templates import default_layout
from app.components.welcome import app_welcome
from app.copilotkit_a2ui_demo import register_a2ui_agent
from app.copilotkit_dashboard_demo import register_dashboard_agent
from app.copilotkit_demo import register_demo_agent
from app.copilotkit_genui_demo import register_genui_agent
from app.copilotkit_route_demo import register_route_agent

# Import pages to ensure they are registered
from app.pages.assistant.admin_assistant import admin_assistant_page  # noqa: F401
from app.pages.assistant.assistant import assistant_page  # noqa: F401
from app.pages.examples.action_bar_examples import action_bar_examples  # noqa: F401
from app.pages.examples.alert_dialog_examples import alert_dialog_examples  # noqa: F401
from app.pages.examples.auto_scroll_examples import auto_scroll_examples  # noqa: F401
from app.pages.examples.button_examples import button_examples  # noqa: F401
from app.pages.examples.charts_examples import charts_examples  # noqa: F401
from app.pages.examples.combobox_examples import combobox_examples  # noqa: F401
from app.pages.examples.copilotkit_examples import (
    copilotkit_examples,  # noqa: F401
)
from app.pages.examples.data_display_examples import (
    data_display_examples,  # noqa: F401
)
from app.pages.examples.data_list_examples import data_list_examples  # noqa: F401
from app.pages.examples.date_examples import date_examples_page  # noqa: F401
from app.pages.examples.effects_examples import effects_examples  # noqa: F401
from app.pages.examples.empty_state_examples import empty_state_examples  # noqa: F401
from app.pages.examples.extensions_examples import extensions_examples  # noqa: F401
from app.pages.examples.feedback_examples import feedback_examples  # noqa: F401
from app.pages.examples.input_examples import input_examples_page  # noqa: F401
from app.pages.examples.inputs_advanced_examples import (
    inputs_advanced_examples,  # noqa: F401
)
from app.pages.examples.layout_examples import layout_examples  # noqa: F401
from app.pages.examples.lightbox_examples import lightbox_examples  # noqa: F401
from app.pages.examples.map_examples import map_examples  # noqa: F401
from app.pages.examples.markdown_preview_examples import (
    markdown_preview_examples,  # noqa: F401
)
from app.pages.examples.menu_examples import menu_examples  # noqa: F401
from app.pages.examples.modal_examples import modal_examples  # noqa: F401
from app.pages.examples.nav_link_examples import nav_link_examples  # noqa: F401
from app.pages.examples.navigation_examples import navigation_examples  # noqa: F401
from app.pages.examples.notifications_examples import (
    notifications_examples,  # noqa: F401
)
from app.pages.examples.nprogress_examples import nprogress_examples_page  # noqa: F401
from app.pages.examples.number_formatter_examples import (
    number_formatter_examples,  # noqa: F401
)
from app.pages.examples.overlay_examples import (
    overlay_examples,  # noqa: F401
)
from app.pages.examples.page_template_examples import (  # noqa: F401
    page_template_aside_example,
    page_template_header_example,
)
from app.pages.examples.resources_schedule_examples import (
    resources_schedule_examples,  # noqa: F401
)
from app.pages.examples.schedule_examples import schedule_examples  # noqa: F401
from app.pages.examples.scroll_area_examples import scroll_area_examples  # noqa: F401
from app.pages.examples.splitter_examples import splitter_examples  # noqa: F401
from app.pages.examples.table_examples import table_examples  # noqa: F401
from app.pages.examples.theme_examples import theme_examples  # noqa: F401
from app.pages.examples.tiptap_examples import tiptap_page  # noqa: F401
from app.pages.examples.toolbar_examples import toolbar_examples  # noqa: F401
from app.pages.examples.tour_examples import tour_examples  # noqa: F401
from app.pages.examples.typography_examples import typography_examples  # noqa: F401
from app.pages.image_creator import image_gallery  # noqa: F401
from app.pages.image_generators import image_generators_page  # noqa: F401
from app.pages.index import index  # noqa: F401
from app.pages.profile import create_profile_page
from app.pages.users import users_page  # noqa: F401

# Register Authentication & User Management Pages
create_login_page(default_layout)
create_profile_page(
    app_navbar(),
    class_name="w-full gap-6 max-w-[800px]",
    padding="2rem",
)
create_password_reset_request_page(default_layout)
create_password_reset_confirm_page(default_layout)
# New OAuth users land here until an admin approves them.
create_welcome_page(default_layout, content=app_welcome)


base_stylesheets = [
    "https://fonts.googleapis.com/css2?family=Roboto+Flex:wght@400;500;600;700;800&display=swap",
    "https://fonts.googleapis.com/css2?family=Audiowide&family=Honk:SHLN@5&family=Major+Mono+Display&display=swap",
    "css/appkit.css",
    "css/react-zoom.css",
]

base_style = {
    "font_family": "Roboto Flex",
    rx.icon: {
        "stroke_width": "1.5px",
    },
}

# Configure the app-level Mantine theme. Forwarded to the root MantineProvider
# that wraps every page. Override per-page with `am.mantine_provider(...)`.
am.set_app_theme(
    am.create_theme(
        primary_color="warm_blue",
        primary_shade={"light": 5, "dark": 6},
        font_family="Roboto Flex",
        headings={"fontFamily": "Roboto Flex", "fontWeight": "600"},
        colors={
            "warm_blue": [
                "#f2f3f5",
                "#e2e4e9",
                "#c3c7d2",
                "#9ea5b8",
                "#76809a",
                "#545e7e",
                "#3d4663",
                "#2c3350",
                "#1c2238",
                "#0e1220",
            ],
        },
    )
)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:  # noqa: ARG001
    """Handle application lifespan events (startup and shutdown)."""
    # Initialize registries
    await ai_model_registry.initialize()
    await generator_registry.initialize()

    # Start job scheduler
    scheduler = PGQueuerScheduler()  # ty: ignore[not-callable]
    scheduler.add_service(FileCleanupService())
    scheduler.add_service(SessionCleanupService(interval_minutes=30))
    scheduler.add_service(ImageCleanupService())
    await scheduler.start()

    yield

    await scheduler.shutdown()


# Create FastAPI app for custom API routes
# NOTE: Do NOT add CORSMiddleware here. See App._add_cors() in Reflex.
api_app = FastAPI(title="AppKit API")
api_app.include_router(image_api_router)
api_app.include_router(mcp_apps_router)
api_app.include_router(mcp_a2ui_router)

copilotkit_settings = copilotkit_config()
if copilotkit_settings.enabled:
    copilotkit_agents = agent_registry()
    register_configured_agents(copilotkit_agents, copilotkit_settings)
    register_demo_agent(copilotkit_agents)
    register_route_agent(copilotkit_agents)
    register_dashboard_agent(copilotkit_agents)
    register_genui_agent(copilotkit_agents, copilotkit_settings)
    register_a2ui_agent(copilotkit_agents, copilotkit_settings)
    api_app.include_router(
        create_copilotkit_router(
            copilotkit_agents,
            conversation_store=conversation_store(copilotkit_settings),
        )
    )


def add_https_middleware(asgi_app: ASGIApp) -> ASGIApp:
    """Correct the scheme behind the proxy and add the security response headers."""
    return ForceHTTPSMiddleware(
        SecurityHeadersMiddleware(asgi_app),
        trusted_hosts=trusted_proxy_hosts_from_env(),
    )


app = rx.App(
    stylesheets=base_stylesheets,
    style=base_style,
    # The session guard sits inside the HTTPS scheme correction, so it already
    # sees the corrected scheme when it issues a redirect or sets a cookie.
    api_transformer=[api_app, add_session_guard, add_https_middleware],
)
# Single wiring point for the WebSocket session filter; consumer apps do the same.
install_session_filter(app)
app.register_lifespan_task(lifespan)
