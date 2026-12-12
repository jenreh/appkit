"""Shared A2UI v1.0 constants."""

from typing import Final

A2UI_VERSION: Final = "1.0"
A2UI_MIME_TYPE: Final = "application/a2ui+json"
BASIC_CATALOG_ID: Final = (
    "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json"
)
APPKIT_MANTINE_CATALOG_ID: Final = (
    "https://github.com/jenreh/appkit/a2ui/catalogs/mantine/v1_0/catalog.json"
)

A2UI_ACTIVITY_TYPE: Final = "a2ui-surface"
A2UI_OPERATIONS_KEY: Final = "a2ui_operations"
A2UI_MESSAGE_ID_PREFIX: Final = "a2ui-surface-"

#: CopilotKit's hidden user message that carries a user action back to the agent.
A2UI_ACTION_MESSAGE_PREFIX: Final = "A2UI user action:\n"
A2UI_ACTION_NAME_PREFIX: Final = "a2ui_action_context_"
A2UI_ACTION_ID_PREFIX: Final = "a2ui-action-user-"

MCP_EXTENSION_ID: Final = "org.a2ui/ui"
MCP_ACTION_TOOL: Final = "a2ui_action"
MCP_ERROR_TOOL: Final = "a2ui_error"
MCP_RESOURCE_SCHEME: Final = "a2ui://"

MAX_COMPONENTS: Final = 400
MAX_DEPTH: Final = 24
ALLOWED_URL_SCHEMES: Final = frozenset({"http", "https", "data"})
