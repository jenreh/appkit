"""All pages of the app."""

from functools import partial

from appkit_apps import Page
from appkit_assistant.components.mcp_oauth import mcp_oauth_callback_content
from appkit_assistant.state.mcp_oauth_state import MCPOAuthState
from appkit_assistant.ui import load_assistant
from appkit_copilotkit_demo.pages import (
    demos_page,
    load_demos,
    load_route_planner,
    route_planner_page,
)
from appkit_demo.components.templates import app_layout
from appkit_demo.pages.assistant.admin_assistant import admin_assistant_page
from appkit_demo.pages.assistant.assistant import assistant_page
from appkit_demo.pages.image_creator import image_gallery
from appkit_demo.pages.image_generators import image_generators_page
from appkit_demo.pages.index import index
from appkit_demo.setup import MCP_CALLBACK

_below_header = partial(app_layout, with_header=True)


def create_pages() -> list[Page]:
    return [
        Page(
            route="/",
            title="Home",
            description="A demo page for the appkit components",
            content=index,
            template=app_layout,
        ),
        Page(
            route="/assistant",
            title="Assistant",
            description="A demo page for the Assistant UI.",
            content=assistant_page,
            template=_below_header,
            on_load=load_assistant(),
        ),
        Page(
            route=MCP_CALLBACK,
            title="MCP Verbindung",
            content=mcp_oauth_callback_content,
            template=lambda content: content,
            on_load=[MCPOAuthState.handle_mcp_oauth_callback],
        ),
        Page(
            route="/image-gallery",
            title="Image Gallery",
            description="Generate and manage AI-created images.",
            content=image_gallery,
            template=_below_header,
        ),
        Page(
            route="/admin/assistant",
            title="Assistant Administration",
            content=admin_assistant_page,
            template=_below_header,
            admin_only=True,
        ),
        Page(
            route="/admin/image-generators",
            title="Bildgenerator-Verwaltung",
            content=image_generators_page,
            template=_below_header,
            admin_only=True,
        ),
        Page(
            route="/examples/copilotkit",
            title="CopilotKit",
            content=demos_page,
            template=app_layout,
            on_load=load_demos(),
        ),
        Page(
            route="/examples/copilotkit-route",
            title="CopilotKit Routes",
            content=route_planner_page,
            template=app_layout,
            on_load=load_route_planner(),
        ),
    ]
