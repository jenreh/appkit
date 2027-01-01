import re
from dataclasses import dataclass

from appkit_auth.public_path import public_path
from appkit_commons.configuration.base import BaseConfig
from appkit_commons.registry import service_registry


class ImageGeneratorConfig(BaseConfig):
    tmp_dir: str = "./uploaded_files"
    """temp directory for storing generated images, default Reflex.dev upload dir"""
    cleanup_days_threshold: int = 60
    """days threshold for automatic cleanup of old images"""
    openai_model: str = "gpt-4.1-mini"
    """OpenAI model for prompt enhancement"""


@dataclass(frozen=True)
class ImageCreatorPaths:
    """Where the browser finds images, without the ``frontend_path``.

    An app that serves them somewhere else registers an instance in the service
    registry before it imports the states.
    """

    api: str = "/api/images"
    """Prefix of the image route as the browser calls it."""
    styles: str = "/styles"
    """Folder with the previews of the styles."""


def image_creator_paths() -> ImageCreatorPaths:
    """The registered paths, or the usual ones."""
    registry = service_registry()
    if registry.has(ImageCreatorPaths):
        return registry.get(ImageCreatorPaths)
    return ImageCreatorPaths()


styles_preset = {
    "Photographic": {
        "path": "/styles/photographic.webp",
        "prompt": "## Style hints: photorealistic 35 mm film-style photograph; natural color balance; ultra-high-definition 4K resolution; authentic film-grain texture; shallow depth-of-field with smooth bokeh; accurate lighting and surface detail",  # noqa: E501
    },
    "Cinematic": {
        "path": "/styles/cinematic.webp",
        "prompt": "## Style hints: dramatic widescreen cinemascope still; high-contrast lighting; rich cinematic color grading; subtle film-grain and vignette; epic composition; emotional atmosphere; high-budget production values",  # noqa: E501
    },
    "Digital Art": {
        "path": "/styles/digitalart.webp",
        "prompt": "## Style hints: ultra-detailed digital painting; painterly brush strokes; vibrant color palette; high-resolution matte-painting style; showcase-grade illustration for ArtStation",  # noqa: E501
    },
    "Concept Art": {
        "path": "/styles/conceptart.webp",
        "prompt": "## Style hints: widescreen concept art: character sheet and environment; dynamic composition; bold silhouettes; high-contrast lighting; subtle lens distortion; stylistic influences from Kim Jung Gi, Zabrocki & Jayison Devadas; trending on ArtStation",  # noqa: E501
    },
    "Sketch": {
        "path": "/styles/sketch.webp",
        "prompt": "## Style hints: hyper-detailed graphite pencil sketch; delicate linework; nuanced cross-hatching and shading; monochrome hand-drawn style; by Paul Cadden",  # noqa: E501
    },
    "Anime": {
        "path": "/styles/anime.webp",
        "prompt": "## Style hints: vibrant anime illustration; expressive large eyes; crisp cel-shading; dynamic poses and linework; detailed character design; featured on Pixiv & ArtStation",  # noqa: E501
    },
    "Cartoon": {
        "path": "/styles/cartoon.webp",
        "prompt": "## Style hints: stylized cartoon illustration; bold outlines; exaggerated, family-friendly character design; flat vibrant colors; dynamic composition; studio-quality render",  # noqa: E501
    },
    "Low Poly": {
        "path": "/styles/lowpoly.webp",
        "prompt": "## Style hints: low-poly isometric 3D render; clean geometric forms; flat shading; minimal polygon count; real-time engine quality; simple white background",  # noqa: E501
    },
}


def prefixed_styles(presets: dict[str, dict[str, str]]) -> dict[str, dict[str, str]]:
    """Copy of ``presets`` whose preview paths fit the app and its path prefix."""
    usual, folder = ImageCreatorPaths().styles, image_creator_paths().styles
    return {
        name: {
            **info,
            "path": public_path(re.sub(rf"^{usual}(?=/)", folder, info["path"])),
        }
        if "path" in info
        else info
        for name, info in presets.items()
    }
