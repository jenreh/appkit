import reflex as rx

import appkit_mantine as mn

from app.components.navbar import app_navbar
from app.components.templates import navbar_layout


@navbar_layout(
    route="/",
    title="Home",
    description="A demo page for the appkit components",
    navbar=app_navbar(),
    with_header=False,
)
def index() -> rx.Component:
    return mn.container(
        mn.stack(
            mn.title("Welcome to appkit!", order=1, size="xl"),
            mn.text(
                "A component library for ",
                rx.link("Reflex.dev", href="https://reflex.dev/", is_external=True),
                " based on ",
                rx.link("Mantine UI", href="https://mantine.dev/", is_external=True),
                mb="lg",
            ),
            mn.text("AI Tools:", fw="bold", size="md"),
            mn.list_(
                mn.list_.item(rx.link("Assistant", href="/assistant")),
                mn.list_.item(rx.link("Image Generator", href="/image-gallery")),
                mn.list_.item(rx.link("CopilotKit", href="/examples/copilotkit")),
                list_style_type="disc",
                type="unordered",
            ),
            mn.text("Components:", fw="bold", size="md"),
            mn.list_(
                mn.list_.item(
                    rx.link(
                        "appkit-mantine and its example gallery",
                        href="https://github.com/jenreh/appkit-mantine",
                        is_external=True,
                    )
                ),
                list_style_type="disc",
                type="unordered",
            ),
            spacing="md",
            mt="0",
            w="100%",
        ),
        size="lg",
        w="100%",
    )
