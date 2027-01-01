"""Roles of the app.

The packages name their roles without a prefix. An app of appkit-host may only use
names that start with its slug, so this app gives them other names at its start.
"""

from typing import Final

from appkit_assistant.roles import (
    ASSISTANT_ADMIN_ROLE,
    ASSISTANT_ADMIN_SKILL_ROLE,
    ASSISTANT_ADVANCED_MODELS_ROLE,
    ASSISTANT_BASIC_MODELS_ROLE,
    ASSISTANT_FILE_UPLOAD_ROLE,
    ASSISTANT_PERPLEXITY_MODEL_ROLE,
    ASSISTANT_USER_ROLE,
    ASSISTANT_WEB_SEARCH_ROLE,
)
from appkit_auth.access import RoleDefinition
from appkit_commons.roles import Role
from appkit_imagecreator.roles import (
    IMAGE_GEN_ADMIN_ROLE,
    IMAGE_GEN_AZURE_ROLE,
    IMAGE_GEN_GOOGLE_ROLE,
    IMAGE_GEN_USER_ROLE,
)

ROLE_PREFIX: Final[str] = "appkit_"

ACCESS_ROLE: Final = RoleDefinition(
    name="appkit_user",
    label="AppKit",
    description="Zugriff auf die App in einem Host mit mehreren Apps",
    group="AppKit",
)

MCP_GROUP: Final[str] = "MCP Servers"

MCP_BASIC_ROLE = Role(
    name="mcp_basic",
    label="MCP Basic",
    description="Zugriff auf MCP Server mit Basis-Modellen (z.B. GPT-3.5)",
    group=MCP_GROUP,
)

MCP_ADVANCED_ROLE = Role(
    name="mcp_advanced",
    label="MCP Advanced",
    description="Zugriff auf MCP Server mit erweiterten Modellen (z.B. GPT-4)",
    group=MCP_GROUP,
)


ALL_ROLES: list[Role] = [
    ASSISTANT_USER_ROLE,
    ASSISTANT_BASIC_MODELS_ROLE,
    ASSISTANT_ADVANCED_MODELS_ROLE,
    ASSISTANT_PERPLEXITY_MODEL_ROLE,
    ASSISTANT_FILE_UPLOAD_ROLE,
    ASSISTANT_WEB_SEARCH_ROLE,
    ASSISTANT_ADMIN_ROLE,
    ASSISTANT_ADMIN_SKILL_ROLE,
    MCP_BASIC_ROLE,
    MCP_ADVANCED_ROLE,
    IMAGE_GEN_USER_ROLE,
    IMAGE_GEN_ADMIN_ROLE,
    IMAGE_GEN_GOOGLE_ROLE,
    IMAGE_GEN_AZURE_ROLE,
]


def role_definitions() -> tuple[RoleDefinition, ...]:
    """The roles as the server knows them, with the names of this app."""
    own = (
        RoleDefinition(**role.model_dump() | {"name": _own_name(role)})
        for role in ALL_ROLES
    )
    return (ACCESS_ROLE, *own)


def use_own_role_names() -> None:
    """Give the roles of the packages the names of this app. Safe to repeat.

    Pages and routes read the names when they are built, so call it before.
    """
    for role in ALL_ROLES:
        role.name = _own_name(role)


def _own_name(role: Role) -> str:
    return f"{ROLE_PREFIX}{role.name.removeprefix(ROLE_PREFIX)}"
