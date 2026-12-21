from typing import Final

import reflex as rx

import appkit_mantine as mn
from appkit_assistant.roles import ASSISTANT_ADMIN_ROLE
from appkit_auth.public_path import public_path
from appkit_commons.configuration.configuration import Environment
from appkit_commons.registry import service_registry
from appkit_imagecreator.roles import IMAGE_GEN_ADMIN_ROLE
from appkit_user.authentication.components.components import requires_role

from app.components.navbar_component import (
    admin_sidebar_item,
    navbar,
)
from app.configuration import AppConfig

_config = service_registry().get(AppConfig)
VERSION: Final[str] = (
    f"{_config.version}-{_config.environment}"
    if _config.environment and _config.environment != Environment.production
    else _config.version
)


def navbar_header() -> rx.Component:
    return mn.stack(
        rx.color_mode_cond(
            rx.image(
                public_path("/img/appkit_logo.svg"),
                class_name="h-[60px]",
                margin="1em 0 1em -9px",
            ),
            rx.image(
                public_path("/img/appkit_logo_dark.svg"),
                class_name="h-[60px]",
                margin="1em 0 1em -9px",
            ),
        ),
        align="start",
        justify="start",
        w="95%",
    )


def navbar_admin_items() -> rx.Component:
    return mn.stack(
        mn.group(
            rx.icon("settings", size=17, margin_right="6px"),
            mn.text("Administration", size="md", fw="regular"),
            align="center",
            w="100%",
            gap="3px",
            p="0.35em",
        ),
        admin_sidebar_item(
            label="Benutzer",
            icon="users",
            url="/admin/users",
        ),
        requires_role(
            admin_sidebar_item(
                label="Assistant",
                icon="bot",
                url="/admin/assistant",
            ),
            role=ASSISTANT_ADMIN_ROLE.name,
        ),
        requires_role(
            admin_sidebar_item(
                label="Bildgenerator",
                icon="image",
                url="/admin/image-generators",
            ),
            role=IMAGE_GEN_ADMIN_ROLE.name,
        ),
        w="95%",
        gap="0px",
    )


def navbar_items() -> rx.Component:
    return mn.stack(
        rx.spacer(min_height="1em"),
        gap="sm",
        w="95%",
    )


def app_navbar() -> rx.Component:
    return navbar(
        navbar_header=navbar_header(),
        navbar_items=navbar_items(),
        navbar_admin_items=navbar_admin_items(),
        version=VERSION,
    )
