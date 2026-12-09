"""CompareSlider, Tilt, DownloadTrigger and Diff examples (Mantine 9.8 / 9.9)."""

from __future__ import annotations

import reflex as rx

import appkit_mantine as mn

from app.components.examples import example_box
from app.components.navbar import app_navbar
from app.components.templates import navbar_layout

_DEMO_IMAGES = (
    "https://raw.githubusercontent.com/mantinedev/mantine/master/.demo/images"
)
_BEFORE = f"{_DEMO_IMAGES}/bg-1.png"
_AFTER = f"{_DEMO_IMAGES}/bg-2.png"

_PREVIOUS_CODE = """def greet(name):
    print("Hello " + name)

greet("world")
"""
_CURRENT_CODE = """def greet(name: str) -> None:
    print(f"Hello {name}")

greet("Mantine")
"""


class EffectsExamplesState(rx.State):
    """State for the effects examples."""

    position: float = 50.0
    csv_rows: int = 3
    downloads: int = 0
    download_error: str = ""

    @rx.event
    def set_position(self, value: float) -> None:
        self.position = value

    @rx.event
    def add_row(self) -> None:
        self.csv_rows += 1

    @rx.event
    def count_download(self) -> None:
        self.downloads += 1

    @rx.event
    def set_download_error(self, message: str) -> None:
        self.download_error = message

    @rx.var
    def csv_text(self) -> str:
        rows = [f"{i},item-{i},{i * 10}" for i in range(1, self.csv_rows + 1)]
        return "id,name,amount\n" + "\n".join(rows) + "\n"


def _compare_examples() -> rx.Component:
    return mn.simple_grid(
        example_box(
            "CompareSlider (controlled)",
            mn.stack(
                mn.compare_slider(
                    before=mn.image(src=_BEFORE, h=220, fit="cover"),
                    after=mn.image(src=_AFTER, h=220, fit="cover"),
                    position=EffectsExamplesState.position,
                    on_position_change=EffectsExamplesState.set_position,
                    aria_label="Compare landscapes",
                    h=220,
                ),
                mn.text(
                    f"Position: {EffectsExamplesState.position}%",
                    size="sm",
                    c="dimmed",
                ),
                gap="sm",
            ),
        ),
        example_box(
            "CompareSlider (vertical, follows hover)",
            mn.compare_slider(
                before=mn.image(src=_AFTER, h=220, fit="cover"),
                after=mn.image(src=_BEFORE, h=220, fit="cover"),
                orientation="vertical",
                change_position_on_hover=True,
                aria_label="Compare landscapes vertically",
                h=220,
            ),
        ),
        cols=2,
        spacing="md",
    )


def _tilt_examples() -> rx.Component:
    return mn.simple_grid(
        example_box(
            "Tilt with glare",
            mn.center(
                mn.tilt(
                    mn.image(src=_BEFORE, h=180, w=280, radius="md"),
                    max_rotate=12,
                    with_glare=True,
                    radius="md",
                ),
            ),
        ),
        example_box(
            "Tilt layers (parallax)",
            mn.center(
                mn.tilt(
                    mn.paper(
                        mn.tilt.layer(
                            mn.title("Mantine 9.9", order=3), depth=1, shift=30
                        ),
                        mn.tilt.layer(
                            mn.text("Layers move by depth", c="dimmed"), depth=0.4
                        ),
                        p="xl",
                        w=280,
                        with_border=True,
                        radius="md",
                    ),
                    max_rotate=18,
                    radius="md",
                ),
            ),
        ),
        cols=2,
        spacing="md",
    )


def _download_and_diff_examples() -> rx.Component:
    state = EffectsExamplesState
    return mn.simple_grid(
        example_box(
            "DownloadTrigger",
            mn.stack(
                mn.group(
                    mn.download_trigger(
                        "Download CSV",
                        data=state.csv_text,
                        file_name="report.csv",
                        mime_type="text/csv",
                        left_section=rx.icon("download", size=16),
                        on_download_complete=state.count_download,
                        on_error=state.set_download_error,
                    ),
                    mn.button("Add row", variant="light", on_click=state.add_row),
                ),
                mn.code(state.csv_text, block=True),
                mn.text(f"Downloads: {state.downloads}", size="sm", c="dimmed"),
                rx.cond(
                    state.download_error,
                    mn.text(state.download_error, c="red", size="sm"),
                    rx.fragment(),
                ),
                gap="sm",
            ),
        ),
        example_box(
            "Diff (split, words)",
            mn.diff(
                previous_value=_PREVIOUS_CODE,
                current_value=_CURRENT_CODE,
                mode="split",
                diff_method="words",
                with_line_numbers=True,
            ),
        ),
        cols=2,
        spacing="md",
    )


@navbar_layout(
    route="/examples/effects",
    title="Effects & Utilities",
    navbar=app_navbar(),
    with_header=False,
)
def effects_examples() -> rx.Component:
    """CompareSlider, Tilt, DownloadTrigger and Diff examples page."""
    return mn.container(
        mn.stack(
            mn.title("Effects & Utilities", order=1, size="xl"),
            mn.text(
                "Before/after comparison, 3D tilt, client-side downloads and "
                "text diffs.",
                size="md",
                c="dimmed",
            ),
            mn.title("CompareSlider", order=2, mt="lg"),
            _compare_examples(),
            mn.title("Tilt", order=2, mt="lg"),
            _tilt_examples(),
            mn.title("DownloadTrigger & Diff", order=2, mt="lg"),
            _download_and_diff_examples(),
            gap="lg",
            w="100%",
            mb="6rem",
        ),
        size="lg",
        w="100%",
    )
