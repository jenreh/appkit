"""Data display component examples."""

from __future__ import annotations

import reflex as rx

import appkit_mantine as mn

from app.components.examples import example_box
from app.components.navbar import app_navbar
from app.components.templates import navbar_layout

TREE_DUMMY_DATA = [
    {
        "label": "components",
        "value": "components",
        "children": [
            {
                "label": "appkit-mantine",
                "value": "appkit-mantine",
                "children": [
                    {
                        "label": "src/appkit_mantine",
                        "value": "appkit-mantine/src",
                        "children": [
                            {
                                "label": "tree.py",
                                "value": "appkit-mantine/src/tree.py",
                            },
                            {
                                "label": "button.py",
                                "value": "appkit-mantine/src/button.py",
                            },
                        ],
                    },
                    {
                        "label": "pyproject.toml",
                        "value": "appkit-mantine/pyproject.toml",
                    },
                ],
            }
        ],
    },
    {
        "label": "app",
        "value": "app",
        "children": [
            {
                "label": "pages",
                "value": "app/pages",
                "children": [
                    {
                        "label": "data_display_examples.py",
                        "value": "app/pages/data_display_examples.py",
                    },
                ],
            }
        ],
    },
]


def _persona_stat_qr() -> rx.Component:
    return mn.simple_grid(
        example_box(
            "Persona",
            mn.stack(
                mn.persona(
                    name="Jane Fisher",
                    secondary_text="Product designer",
                    tertiary_text="Berlin office",
                    presence="available",
                    size="lg",
                ),
                mn.persona(
                    name="Omar Haddad",
                    secondary_text="Out until Monday",
                    presence={"status": "away", "outOfOffice": True},
                ),
                mn.persona(name="Lea Wong", presence="busy", text_position="below"),
                gap="md",
            ),
        ),
        example_box(
            "Stat",
            mn.simple_grid(
                mn.stat(
                    label="Revenue",
                    value=45231.89,
                    prefix="$",
                    thousand_separator=",",
                    decimal_scale=2,
                    fixed_decimal_scale=True,
                    diff=12.5,
                ),
                mn.stat(label="Churn", value=3.2, suffix="%", diff=-0.8),
                mn.stat(label="Active users", value=1820, loading=True),
                mn.stat.countdown(
                    label="Sale ends in",
                    value=1_893_456_000_000,
                    format="D [d] HH:mm:ss",
                ),
                cols=2,
                spacing="lg",
            ),
        ),
        example_box(
            "QRCode",
            mn.group(
                mn.qr_code(value="https://mantine.dev", size=140),
                mn.qr_code(
                    value="https://reflex.dev",
                    size=140,
                    color="blue",
                    error_correction_level="H",
                    logo=mn.theme_icon(rx.icon("zap", size=16), radius="xl"),
                ),
                gap="lg",
            ),
        ),
        cols=3,
        spacing="md",
    )


@navbar_layout(
    route="/examples/data-display",
    title="Data Display",
    navbar=app_navbar(),
    with_header=False,
)
def data_display_examples() -> rx.Component:
    """Consolidated data display components examples page."""
    return mn.container(
        mn.stack(
            mn.title("Data Display", order=1, size="xl"),
            mn.text(
                "Components for displaying data and content.",
                size="md",
                c="dimmed",
            ),
            example_box(
                "Basic Accordion",
                mn.accordion(
                    mn.accordion.item(
                        mn.accordion.control("Section 1"),
                        mn.accordion.panel("Content for section 1"),
                        value="1",
                    ),
                    mn.accordion.item(
                        mn.accordion.control("Section 2"),
                        mn.accordion.panel("Content for section 2"),
                        value="2",
                    ),
                    mn.accordion.item(
                        mn.accordion.control("Section 3"),
                        mn.accordion.panel("Content for section 3"),
                        value="3",
                    ),
                    default_value="1",
                    variant="separated",
                    radius="md",
                ),
            ),
            example_box(
                "Single Mode (disable_collapse)",
                mn.accordion(
                    mn.accordion.item(
                        mn.accordion.control("Always one open"),
                        mn.accordion.panel(
                            "Clicking the open control again does not collapse "
                            "this item — one section always stays open."
                        ),
                        value="1",
                    ),
                    mn.accordion.item(
                        mn.accordion.control("Switch to me"),
                        mn.accordion.panel(
                            "Opening another item is the only way to change the state."
                        ),
                        value="2",
                    ),
                    default_value="1",
                    disable_collapse=True,
                    variant="contained",
                    radius="md",
                ),
            ),
            example_box(
                "Advanced Tree (Lines)",
                mn.stack(
                    mn.tree(
                        data=TREE_DUMMY_DATA,
                        with_lines=True,
                        render_node=rx.Var(
                            "({ node, expanded, hasChildren, elementProps }) => ("
                            "<div style={{ display: 'flex', alignItems: 'center', "
                            "gap: '8px' }} {...elementProps}>"
                            "   {hasChildren && <span>{expanded ? '[-]' : '[+]'}"
                            "</span>}"
                            "   {!hasChildren && <span style={{ width: 14 }}></span>}"
                            "   <span style={{ fontSize: '14px' }}>{node.label}</span>"
                            "</div>"
                            ")"
                        ),
                    ),
                    w="100%",
                ),
            ),
            mn.simple_grid(
                example_box(
                    "Basic Avatars",
                    mn.group(
                        mn.avatar(
                            src="https://avatars.githubusercontent.com/u/10353856?s=200&v=4",
                            radius="xl",
                        ),
                        mn.avatar(name="JS", color="blue", radius="xl"),
                        mn.avatar(radius="xl"),
                    ),
                ),
                example_box(
                    "Avatar Group",
                    mn.avatar.group(
                        mn.avatar(
                            src="https://avatars.githubusercontent.com/u/10353856?s=200&v=4",
                            radius="xl",
                        ),
                        mn.avatar(name="AB", color="red", radius="xl"),
                        mn.avatar(name="+5", color="gray", radius="xl"),
                    ),
                ),
                cols=2,
                spacing="md",
            ),
            mn.simple_grid(
                example_box(
                    "Card with Image",
                    mn.card(
                        mn.card.section(
                            mn.image(
                                src="https://raw.githubusercontent.com/mantinedev/mantine/master/.demo/images/bg-8.png",
                                h=160,
                                alt="Norway",
                            )
                        ),
                        mn.group(
                            rx.text("Norway Fjord Adventures", weight="medium"),
                            mn.button(
                                "On Sale", variant="light", color="blue", size="xs"
                            ),
                            justify="space-between",
                            mt="md",
                            mb="xs",
                        ),
                        rx.text(
                            "With Fjord Tours you can explore more of the magical "
                            "fjord landscapes...",
                            size="2",
                            color="gray",
                        ),
                        mn.button(
                            "Book classic tour now",
                            variant="light",
                            color="blue",
                            full_width=True,
                            mt="md",
                            radius="md",
                        ),
                        radius="md",
                        with_border=True,
                        w="350px",
                    ),
                ),
                # Timeline
                example_box(
                    "Activity Timeline",
                    mn.timeline(
                        mn.timeline.item(
                            rx.text("Git repository created", size="2"),
                            title="New Branch",
                            bullet=rx.icon("git-branch", size=12),
                        ),
                        mn.timeline.item(
                            rx.text("Commited changes", size="2"),
                            title="Commit",
                            bullet=rx.icon("git-commit-horizontal", size=12),
                        ),
                        mn.timeline.item(
                            rx.text("Pull request created", size="2"),
                            title="Pull Request",
                            bullet=rx.icon("git-pull-request", size=12),
                            line_variant="dashed",
                        ),
                        mn.timeline.item(
                            rx.text("Deployed to production", size="2"),
                            title="Deployment",
                            bullet=rx.icon("rocket", size=12),
                        ),
                        active=1,
                        bullet_size=24,
                        line_width=2,
                    ),
                ),
                # Timeline with opposite content (centered layout)
                example_box(
                    "Timeline with Opposite Content",
                    mn.timeline(
                        mn.timeline.item(
                            rx.text("Repository initialized", size="2"),
                            title="Kickoff",
                            opposite=mn.text("09:00", size="xs", c="dimmed"),
                        ),
                        mn.timeline.item(
                            rx.text("First review round done", size="2"),
                            title="Review",
                            opposite=mn.text("11:30", size="xs", c="dimmed"),
                        ),
                        mn.timeline.item(
                            rx.text("Released to production", size="2"),
                            title="Release",
                            opposite=mn.text("16:45", size="xs", c="dimmed"),
                        ),
                        active=1,
                        bullet_size=20,
                        line_width=2,
                        # Centered layout splits the width 1fr/1fr around the
                        # line — cap it so the opposite column stays readable.
                        maw="320px",
                    ),
                ),
                # Timeline with alternating sides (alternate on single items)
                example_box(
                    "Timeline with Alternating Sides",
                    mn.timeline(
                        mn.timeline.item(
                            rx.text("Repository initialized", size="2"),
                            title="Kickoff",
                            opposite=mn.text("09:00", size="xs", c="dimmed"),
                        ),
                        mn.timeline.item(
                            rx.text("First review round done", size="2"),
                            title="Review",
                            opposite=mn.text("11:30", size="xs", c="dimmed"),
                            alternate=True,
                        ),
                        mn.timeline.item(
                            rx.text("Released to production", size="2"),
                            title="Release",
                            opposite=mn.text("16:45", size="xs", c="dimmed"),
                        ),
                        active=1,
                        bullet_size=20,
                        line_width=2,
                        maw="320px",
                    ),
                ),
                cols=2,
                spacing="md",
            ),
            mn.simple_grid(
                example_box(
                    "Standard Image",
                    mn.image(
                        src="https://raw.githubusercontent.com/mantinedev/mantine/master/.demo/images/bg-8.png",
                        radius="md",
                        caption="My Image",
                    ),
                ),
                example_box(
                    "With Fallback",
                    mn.image(
                        src="invalid-src",
                        h=200,
                        fallback_src="https://placehold.co/200x200?text=Placeholder",
                        radius="md",
                    ),
                ),
                cols=2,
                spacing="md",
            ),
            mn.simple_grid(
                example_box(
                    "Processing",
                    mn.center(
                        mn.indicator(
                            mn.avatar(
                                radius="xl",
                                size="lg",
                                src="https://avatars.githubusercontent.com/u/10353856?s=200&v=4",
                            ),
                            inline=True,
                            size=16,
                            processing=True,
                            color="red",
                        ),
                        p="md",
                    ),
                ),
                example_box(
                    "With Label",
                    mn.center(
                        mn.indicator(
                            mn.avatar(
                                radius="xl",
                                size="lg",
                                src="https://avatars.githubusercontent.com/u/10353856?s=200&v=4",
                            ),
                            inline=True,
                            label="New",
                            size=16,
                            color="blue",
                        ),
                        p="md",
                    ),
                ),
                cols=2,
                spacing="md",
            ),
            mn.title("Display Utilities", order=2, mt="lg"),
            mn.simple_grid(
                example_box(
                    "BackgroundImage",
                    mn.background_image(
                        mn.stack(
                            mn.title("Cover panel", order=3, c="white"),
                            mn.text("Text remains normal content.", c="white"),
                            gap="xs",
                            p="xl",
                        ),
                        src="https://raw.githubusercontent.com/mantinedev/mantine/master/.demo/images/bg-8.png",
                        radius="md",
                    ),
                ),
                example_box(
                    "ColorSwatch",
                    mn.group(
                        mn.color_swatch(color="#228be6"),
                        mn.color_swatch(color="#12b886", size=32, with_shadow=True),
                        mn.color_swatch(color="#fa5252", radius="sm"),
                    ),
                ),
                example_box(
                    "Kbd",
                    mn.group(
                        mn.kbd("Cmd"),
                        mn.kbd("K"),
                        mn.text("opens the command menu", c="dimmed"),
                        gap="xs",
                    ),
                ),
                example_box(
                    "Spoiler",
                    mn.spoiler(
                        mn.text(
                            "This long content starts compact and can be expanded "
                            "when the reader wants the full details. It is useful "
                            "for notes, previews, and changelog entries."
                        ),
                        max_height=48,
                        show_label="Show more",
                        hide_label="Hide",
                    ),
                ),
                example_box(
                    "ThemeIcon",
                    mn.group(
                        mn.theme_icon(rx.icon("bell"), color="blue", radius="xl"),
                        mn.theme_icon(
                            rx.icon("check"),
                            color="teal",
                            variant="light",
                            radius="xl",
                        ),
                        mn.theme_icon(
                            rx.icon("sparkles"),
                            variant="gradient",
                            gradient={"from": "orange", "to": "red"},
                            radius="xl",
                        ),
                    ),
                ),
                example_box(
                    "JsonViewer (Mantine 9.7)",
                    mn.json_viewer(
                        value={
                            "name": "appkit",
                            "version": "1.17.0",
                            "tags": ["reflex", "mantine"],
                            "nested": {"enabled": True, "count": 3, "ratio": None},
                        },
                        root_name="package",
                        default_expand_depth=2,
                        with_copy_button=True,
                        with_controls=True,
                        with_types=True,
                        with_size=True,
                        with_border=True,
                    ),
                ),
                cols=2,
                spacing="md",
            ),
            mn.title("Persona, Stat & QR Code", order=2, mt="lg"),
            _persona_stat_qr(),
            spacing="md",
            w="100%",
            mb="6rem",
        ),
        size="lg",
        w="100%",
    )
