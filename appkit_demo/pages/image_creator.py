"""Image Gallery page with authentication wrapper.

This page provides the new image creator UI with a modern gallery interface.
"""

import reflex as rx

from appkit_demo.roles import IMAGE_GEN_USER_ROLE
from appkit_imagecreator.pages import image_generator_page
from appkit_user.authentication.components.components import requires_role


def image_gallery() -> rx.Component:
    """Image gallery page with role-based access control."""
    return requires_role(
        image_generator_page(),
        role=IMAGE_GEN_USER_ROLE.name,
    )
