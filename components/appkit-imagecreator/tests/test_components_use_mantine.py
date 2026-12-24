"""The image creator UI is built from appkit_mantine, not from Radix Themes."""

from collections.abc import Callable

import pytest
import reflex as rx

from appkit_imagecreator.components.history import history_drawer
from appkit_imagecreator.components.image_generator_table import (
    image_generators_table,
)
from appkit_imagecreator.components.images import image_grid, image_zoom_modal
from appkit_imagecreator.components.prompt import prompt_input_bar
from appkit_imagecreator.pages import gallery_header

# Mantine has no loader that looks like the Radix spinner.
ALLOWED_RADIX_TAGS = {"Spinner"}


@pytest.mark.parametrize(
    "build",
    [
        gallery_header,
        history_drawer,
        image_generators_table,
        image_grid,
        image_zoom_modal,
        prompt_input_bar,
    ],
)
def test_no_radix_themes_components(build: Callable[[], rx.Component]) -> None:
    radix_tags = {
        var.tag
        for library, imported in build()._get_all_imports().items()
        if library.startswith("@radix-ui/themes")
        for var in imported
        if var.tag
    }

    assert radix_tags <= ALLOWED_RADIX_TAGS
