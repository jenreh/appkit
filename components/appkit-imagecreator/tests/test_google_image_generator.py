# ruff: noqa: ARG002, SLF001, S105, S106
"""Tests for GoogleImageGenerator.

Covers init, aspect ratio calculation, prompt enhancement,
image generation, and image editing flows.
"""

from __future__ import annotations

import base64
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from appkit_imagecreator.backend.generators.google import (
    GoogleImageGenerator,
)
from appkit_imagecreator.backend.models import (
    GenerationInput,
    ImageModel,
    ImageResponseState,
)

_PATCH = "appkit_imagecreator.backend.generators.google"


def _model(model_id: str = "imagen-4") -> ImageModel:
    return ImageModel(id=model_id, model=model_id, label="Imagen 4")


def _gen(
    api_key: str = "google-key",
    models: ImageModel | None = None,
) -> GoogleImageGenerator:
    with patch(f"{_PATCH}.genai") as mock_genai:
        mock_genai.Client.return_value = MagicMock()
        return GoogleImageGenerator(
            model=models or _model(),
            api_key=api_key,
        )


def _interaction(*blocks: SimpleNamespace, text: str | None = None) -> SimpleNamespace:
    """Fake Interaction with one model_output step holding *blocks*."""
    step = SimpleNamespace(type="model_output", content=list(blocks))
    return SimpleNamespace(steps=[step], output_text=text)


def _image_block(data: bytes, mime: str = "image/png") -> SimpleNamespace:
    return SimpleNamespace(
        type="image", data=base64.b64encode(data).decode(), mime_type=mime
    )


def _mock_create(gen: GoogleImageGenerator, result: object) -> AsyncMock:
    create = AsyncMock(return_value=result)
    gen.client.aio.interactions.create = create
    return create


# ============================================================================
# Initialization
# ============================================================================


class TestInit:
    def test_basic(self) -> None:
        gen = _gen()
        assert gen.model.model == "imagen-4"
        assert gen.client is not None

    def test_no_api_key(self) -> None:
        with patch(f"{_PATCH}.genai") as mock_genai:
            mock_genai.Client.return_value = MagicMock()
            gen = GoogleImageGenerator(model=_model(), api_key=None)
        assert gen.client is not None  # Client still created


# ============================================================================
# _aspect_ratio
# ============================================================================


class TestAspectRatio:
    @pytest.mark.parametrize(
        ("width", "height", "expected"),
        [
            (1024, 1024, "1:1"),
            (1920, 1080, "16:9"),
            (1080, 1920, "9:16"),
            (800, 600, "4:3"),
            (600, 800, "3:4"),
        ],
    )
    def test_ratios(self, width: int | None, height: int | None, expected: str) -> None:
        gen = _gen()
        assert gen._aspect_ratio(width, height) == expected

    def test_wide_ratio(self) -> None:
        gen = _gen()
        # 2048 x 512 = ratio 4.0, closest should be "4:1" or similar
        result = gen._aspect_ratio(2048, 512)
        assert ":" in result  # Should return a valid ratio string

    def test_tall_ratio(self) -> None:
        gen = _gen()
        result = gen._aspect_ratio(512, 2048)
        assert ":" in result


# ============================================================================
# _enhance_prompt
# ============================================================================


class TestEnhancePrompt:
    @pytest.mark.asyncio
    async def test_success(self) -> None:
        gen = _gen()
        create = _mock_create(gen, _interaction(text="Enhanced beautiful sunset"))
        result = await gen._enhance_prompt(
            GenerationInput(prompt="sunset", enhance_prompt=True)
        )
        assert result == "Enhanced beautiful sunset"
        kwargs = create.call_args.kwargs
        assert kwargs["model"] == GoogleImageGenerator.ENHANCEMENT_MODEL
        assert kwargs["store"] is False

    @pytest.mark.asyncio
    async def test_no_enhancement(self) -> None:
        gen = _gen()
        result = await gen._enhance_prompt(
            GenerationInput(prompt="original", enhance_prompt=False)
        )
        assert result == "original"

    @pytest.mark.asyncio
    async def test_error_fallback(self) -> None:
        gen = _gen()
        gen.client.aio.interactions.create = AsyncMock(side_effect=RuntimeError("x"))
        inp = GenerationInput(prompt="original", enhance_prompt=True)
        assert await gen._enhance_prompt(inp) == "original"


# ============================================================================
# _interactions_image
# ============================================================================


class TestInteractionsImage:
    @pytest.mark.asyncio
    async def test_collects_all_blocks_with_own_mime(self) -> None:
        gen = _gen()
        _mock_create(
            gen,
            _interaction(
                _image_block(b"a", "image/jpeg"),
                SimpleNamespace(type="text", text="hi"),
                _image_block(b"b", "image/webp"),
            ),
        )
        images = await gen._interactions_image("p")
        assert [(i.image_bytes, i.content_type) for i in images] == [
            (b"a", "image/jpeg"),
            (b"b", "image/webp"),
        ]

    @pytest.mark.asyncio
    async def test_request_shape(self) -> None:
        gen = _gen()
        create = _mock_create(gen, _interaction(_image_block(b"a")))
        await gen._interactions_image(
            "prompt",
            [(b"ref", "image/png")],
            response_format={"aspect_ratio": "1:1"},
            generation_config={"seed": 1},
        )
        kwargs = create.call_args.kwargs
        assert kwargs["input"][0] == {
            "type": "image",
            "data": base64.b64encode(b"ref").decode(),
            "mime_type": "image/png",
        }
        assert kwargs["input"][-1] == {"type": "text", "text": "prompt"}
        assert kwargs["response_format"] == {"type": "image", "aspect_ratio": "1:1"}
        assert kwargs["generation_config"] == {"seed": 1}
        assert kwargs["store"] is False

    @pytest.mark.asyncio
    async def test_skips_non_output_steps(self) -> None:
        gen = _gen()
        interaction = SimpleNamespace(
            steps=[
                SimpleNamespace(type="thought", content=None),
                SimpleNamespace(type="model_output", content=[_image_block(b"a")]),
            ],
            output_text=None,
        )
        _mock_create(gen, interaction)
        assert len(await gen._interactions_image("p")) == 1


# ============================================================================
# _perform_generation
# ============================================================================


class TestPerformGeneration:
    @pytest.mark.asyncio
    async def test_basic(self) -> None:
        gen = _gen()
        mock_image = MagicMock()
        mock_image.image.image_bytes = b"fake-image-data"
        mock_response = MagicMock()
        mock_response.generated_images = [mock_image]
        gen.client.aio.models.generate_images = AsyncMock(return_value=mock_response)
        inp = GenerationInput(
            prompt="sunset", enhance_prompt=False, width=1024, height=768
        )
        result = await gen._perform_generation(inp)
        assert result.state == ImageResponseState.SUCCEEDED
        assert len(result.generated_images) == 1

    @pytest.mark.asyncio
    async def test_no_images(self) -> None:
        gen = _gen()
        mock_response = MagicMock()
        mock_response.generated_images = None
        gen.client.aio.models.generate_images = AsyncMock(return_value=mock_response)
        inp = GenerationInput(prompt="test", enhance_prompt=False)
        result = await gen._perform_generation(inp)
        assert result.state == ImageResponseState.FAILED

    @pytest.mark.asyncio
    async def test_with_enhancement(self) -> None:
        gen = _gen()
        mock_image = MagicMock()
        mock_image.image.image_bytes = b"data"
        mock_response = MagicMock()
        mock_response.generated_images = [mock_image]
        gen.client.aio.models.generate_images = AsyncMock(return_value=mock_response)
        _mock_create(gen, _interaction(text="Better sunset"))
        inp = GenerationInput(prompt="sunset", enhance_prompt=True)
        result = await gen._perform_generation(inp)
        assert result.state == ImageResponseState.SUCCEEDED
        assert result.enhanced_prompt == "Better sunset"

    @pytest.mark.asyncio
    async def test_error(self) -> None:
        gen = _gen()
        gen.client.aio.models.generate_images = AsyncMock(
            side_effect=RuntimeError("API error")
        )
        inp = GenerationInput(prompt="test", enhance_prompt=False)
        result = await gen._perform_generation(inp)
        assert result.state == ImageResponseState.FAILED
        assert "API error" in result.error


# ============================================================================
# _perform_edit
# ============================================================================


class TestPerformEdit:
    @pytest.mark.asyncio
    async def test_basic(self) -> None:
        gen = _gen()
        create = _mock_create(gen, _interaction(_image_block(b"edited-image")))
        inp = GenerationInput(prompt="edit this", enhance_prompt=False)
        result = await gen._perform_edit(inp, [(b"src-image", "image/png")])
        assert result.state == ImageResponseState.SUCCEEDED
        assert len(result.generated_images) == 1
        assert create.call_args.kwargs["input"][0]["type"] == "image"

    @pytest.mark.asyncio
    async def test_error(self) -> None:
        gen = _gen()
        gen.client.aio.interactions.create = AsyncMock(
            side_effect=RuntimeError("edit fail")
        )
        inp = GenerationInput(prompt="edit", enhance_prompt=False)
        result = await gen._perform_edit(inp, [(b"src", "image/png")])
        assert result.state == ImageResponseState.FAILED
        assert "edit fail" in result.error

    @pytest.mark.asyncio
    async def test_text_response_no_images(self) -> None:
        gen = _gen()
        _mock_create(
            gen, _interaction(SimpleNamespace(type="text", text="cannot edit"))
        )
        inp = GenerationInput(prompt="edit", enhance_prompt=False)
        result = await gen._perform_edit(inp, [(b"src", "image/png")])
        assert result.state == ImageResponseState.FAILED

    @pytest.mark.asyncio
    async def test_no_steps(self) -> None:
        gen = _gen()
        _mock_create(gen, SimpleNamespace(steps=None, output_text=None))
        inp = GenerationInput(prompt="edit", enhance_prompt=False)
        result = await gen._perform_edit(inp, [(b"src", "image/png")])
        assert result.state == ImageResponseState.FAILED
