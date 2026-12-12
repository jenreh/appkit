"""A2UI surface in the conversation (``org.a2ui/ui`` MCP extension).

Actions are posted by the browser to ``/api/mcp-a2ui/{server_id}/action``
(no ``frontend_path`` prefix: it is a backend REST URL).
"""

import reflex as rx

import appkit_mantine as mn
from appkit_a2ui.components import a2ui_surface
from appkit_assistant.backend.schemas import A2uiViewData


def a2ui_view(view_data: A2uiViewData) -> rx.Component:
    """Card with the server badge and the interactive A2UI surface."""
    api_url = (rx.config.get_config().api_url or "").rstrip("/")
    return mn.stack(
        mn.badge(
            view_data.server_name,
            variant="light",
            color="violet",
            size="sm",
            radius="sm",
        ),
        mn.card(
            a2ui_surface(
                view_data.messages_json,
                view_data.surface_id,
                action_url=f"{api_url}/api/mcp-a2ui/"
                + view_data.server_id.to(str)
                + "/action",
                key=view_data.id,
            ),
            w="100%",
            mt="0",
            p="md",
            shadow="sm",
            with_border=True,
        ),
        gap="3px",
        key=view_data.id,
    )
