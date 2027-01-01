"""An app can serve the images below a path of its own."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI

from appkit_commons.registry import service_registry
from appkit_imagecreator.backend.image_api import create_image_router
from appkit_imagecreator.backend.models import GeneratedImageModel
from appkit_imagecreator.configuration import (
    ImageCreatorPaths,
    prefixed_styles,
    styles_preset,
)


@pytest.fixture(autouse=True)
def _restore_registry() -> Iterator[None]:
    saved = service_registry().snapshot()
    yield
    service_registry().restore(saved)


@pytest.fixture
def _below_a_path() -> None:
    service_registry().register(
        ImageCreatorPaths(api="/tools/api/images", styles="/external/tools/styles")
    )


@pytest.mark.usefixtures("_below_a_path")
def test_images_have_the_address_of_their_app() -> None:
    image = GeneratedImageModel(
        id=42, user_id=1, prompt="Test", model="m", width=1, height=1
    )

    assert image.image_url.endswith("/tools/api/images/42")


@pytest.mark.usefixtures("_below_a_path")
def test_the_app_brings_its_own_previews() -> None:
    styles = prefixed_styles(styles_preset)

    assert styles["Anime"]["path"] == "/external/tools/styles/anime.webp"


def test_the_router_gets_its_prefix_from_the_app() -> None:
    app = FastAPI()
    app.include_router(create_image_router("/images"))

    assert list(app.openapi()["paths"]) == ["/images/{image_id}"]
