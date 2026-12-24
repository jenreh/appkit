# Tests

Run them from the root of the repository, with its configuration. Otherwise async tests fail:

```bash
uv run pytest -c pyproject.toml components/appkit-imagecreator/tests
```

In `conftest.py`, load the shared fixtures before any module of the package. They register the configuration that the modules read during their import, and give you `async_session` with an SQLite database in memory.

```python
from collections.abc import Iterator
from unittest.mock import AsyncMock, patch

import pytest

import appkit_commons.testing  # noqa: F401

pytest_plugins = ["appkit_commons.testing"]


@pytest.fixture(autouse=True)
def caller_is_admin() -> Iterator[None]:
    """Let the guarded admin handlers run."""
    with patch(
        "appkit_user.authentication.decorators._denial",
        AsyncMock(return_value=(False, None)),
    ):
        yield
```

## What to replace

| Test of | Patch |
| --- | --- |
| A generator | The provider's client in the module, for example `appkit_imagecreator.backend.generators.openai.AsyncOpenAI` |
| `ImageGalleryState` | `appkit_imagecreator.state.generator_registry` |
| Code that uses the registry | Nothing. Call `register()` on a new `ImageGeneratorRegistry()`. |

```python
from appkit_imagecreator.backend.generator_registry import ImageGeneratorRegistry
from appkit_imagecreator.backend.models import (
    GenerationInput,
    ImageGenerator,
    ImageGeneratorResponse,
    ImageModel,
    ImageResponseState,
)


class BrokenGenerator(ImageGenerator):
    async def _perform_generation(
        self, input_data: GenerationInput
    ) -> ImageGeneratorResponse:
        raise TimeoutError("too slow")


async def test_an_error_becomes_a_failed_response() -> None:
    registry = ImageGeneratorRegistry()
    model = ImageModel(id="broken", model="broken-1", label="Broken")
    registry.register(BrokenGenerator(model=model, api_key="test"))

    response = await registry.get("broken").generate(GenerationInput(prompt="a cat"))

    assert response.state == ImageResponseState.FAILED
    assert response.error == "too slow"
```
