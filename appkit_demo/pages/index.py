import reflex as rx

import appkit_mantine as mn
from appkit_demo.plugin import plugin


def index() -> rx.Component:
    route = plugin.context.route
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
                mn.list_.item(rx.link("Assistant", href=route("/assistant"))),
                mn.list_.item(rx.link("Image Generator", href=route("/image-gallery"))),
                mn.list_.item(
                    rx.link("CopilotKit", href=route("/examples/copilotkit"))
                ),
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
