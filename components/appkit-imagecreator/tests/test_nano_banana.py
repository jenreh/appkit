# ruff: noqa: ARG002, SLF001, S105, S106
"""Tests for NanoBananaImageGenerator.

Covers _perform_generation: success, no images, exception,
config mapping, concurrency and aspect ratio.
"""

from __future__ import annotations

import base64
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from appkit_imagecreator.backend.generators.nano_banana import (
    NanoBananaImageGenerator,
)
from appkit_imagecreator.backend.models import (
    GenerationInput,
    ImageResponseState,
)

_PATCH = "appkit_imagecreator.backend.generators.nano_banana"


def _model(
    model_id: str = "nano-banana",
    model_name: str = "gemini-2.0-flash-exp",
    config: dict | None = None,
) -> MagicMock:
    m = MagicMock()
    m.id = model_id
    m.model = model_name
    m.config = config
    return m


def _input(
    prompt: str = "a cat",
    width: int = 1024,
    height: int = 1024,
) -> GenerationInput:
    return GenerationInput(
        prompt=prompt,
        width=width,
        height=height,
        enhance_prompt=False,
    )


def _make_generator(
    model: MagicMock | None = None,
) -> NanoBananaImageGenerator:
    """Create generator with mocked client."""
    m = model or _model()
    with patch("appkit_imagecreator.backend.generators.google.genai"):
        gen = NanoBananaImageGenerator(model=m, api_key="key")
    gen.client = MagicMock()
    return gen


def _images(*datas: bytes, mime: str = "image/png") -> SimpleNamespace:
    """Fake Interaction with one model_output step of image blocks."""
    blocks = [
        SimpleNamespace(type="image", data=base64.b64encode(d).decode(), mime_type=mime)
        for d in datas
    ]
    step = SimpleNamespace(type="model_output", content=blocks)
    return SimpleNamespace(steps=[step], output_text=None)


def _set_create(gen: NanoBananaImageGenerator, **kwargs: object) -> AsyncMock:
    create = AsyncMock(**kwargs)
    gen.client.aio.interactions.create = create
    return create


class TestPerformGeneration:
    @pytest.mark.asyncio
    async def test_success(self) -> None:
        gen = _make_generator()
        create = _set_create(gen, return_value=_images(b"\x89PNG"))

        result = await gen._perform_generation(_input())

        assert result.state == ImageResponseState.SUCCEEDED
        assert len(result.generated_images) == 1
        assert result.generated_images[0].content_type == "image/png"
        kwargs = create.call_args.kwargs
        assert kwargs["store"] is False
        assert kwargs["response_format"] == {"type": "image", "aspect_ratio": "1:1"}

    @pytest.mark.asyncio
    async def test_no_images(self) -> None:
        gen = _make_generator()
        _set_create(gen, return_value=SimpleNamespace(steps=[], output_text=None))

        result = await gen._perform_generation(_input())

        assert result.state == ImageResponseState.FAILED
        assert "No images" in (result.error or "")

    @pytest.mark.asyncio
    async def test_exception(self) -> None:
        gen = _make_generator()
        _set_create(gen, side_effect=RuntimeError("API error"))

        result = await gen._perform_generation(_input())

        assert result.state == ImageResponseState.FAILED
        assert "API error" in (result.error or "")

    @pytest.mark.asyncio
    async def test_n_runs_concurrent_requests(self) -> None:
        gen = _make_generator()
        create = _set_create(gen, return_value=_images(b"x"))
        inp = GenerationInput(prompt="cat", n=3, enhance_prompt=False)

        result = await gen._perform_generation(inp)

        assert create.await_count == 3
        assert len(result.generated_images) == 3

    @pytest.mark.asyncio
    async def test_config_mapping(self) -> None:
        gen = _make_generator(
            _model(
                config={
                    "aspect_ratio": "16:9",
                    "image_size": "2K",
                    "background": "transparent",
                    "output_mime_type": "image/webp",
                    "temperature": 0.5,
                    "bogus": 1,
                }
            )
        )
        create = _set_create(gen, return_value=_images(b"x", mime="image/webp"))

        result = await gen._perform_generation(_input())

        kwargs = create.call_args.kwargs
        assert kwargs["response_format"] == {
            "type": "image",
            "aspect_ratio": "16:9",
            "image_size": "2K",
            "background": "transparent",
            "mime_type": "image/webp",
        }
        assert kwargs["generation_config"] == {"temperature": 0.5}
        assert result.generated_images[0].content_type == "image/webp"

    @pytest.mark.asyncio
    async def test_mime_type_key(self) -> None:
        gen = _make_generator(_model(config={"mime_type": "image/jpeg"}))
        create = _set_create(gen, return_value=_images(b"x"))

        await gen._perform_generation(_input(width=1920, height=1080))

        rf = create.call_args.kwargs["response_format"]
        assert rf["mime_type"] == "image/jpeg"
        assert rf["aspect_ratio"] == "16:9"
        assert "generation_config" not in create.call_args.kwargs
