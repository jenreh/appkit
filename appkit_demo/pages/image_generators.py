"""Admin page for managing image generator models."""

import reflex as rx

import appkit_mantine as mn
from appkit_demo.roles import IMAGE_GEN_AZURE_ROLE, IMAGE_GEN_GOOGLE_ROLE
from appkit_imagecreator.components.image_generator_table import (
    image_generators_table,
)
from appkit_ui.components.header import header
from appkit_user.authentication.components.components import (
    requires_admin,
)

ROLE_LABELS: dict[str, str] = {
    IMAGE_GEN_AZURE_ROLE.name: IMAGE_GEN_AZURE_ROLE.label,
    IMAGE_GEN_GOOGLE_ROLE.name: IMAGE_GEN_GOOGLE_ROLE.label,
}

AVAILABLE_ROLES = [
    {
        "value": IMAGE_GEN_AZURE_ROLE.name,
        "label": IMAGE_GEN_AZURE_ROLE.label,
    },
    {
        "value": IMAGE_GEN_GOOGLE_ROLE.name,
        "label": IMAGE_GEN_GOOGLE_ROLE.label,
    },
]


def image_generators_page() -> rx.Component:
    """Admin page for managing image generator models."""
    return requires_admin(
        mn.stack(
            header("Bildgenerator-Verwaltung"),
            image_generators_table(
                role_labels=ROLE_LABELS,
                available_roles=AVAILABLE_ROLES,
            ),
            w="100%",
            p="2rem",
            maw="1200px",
            mx="auto",
        ),
    )
