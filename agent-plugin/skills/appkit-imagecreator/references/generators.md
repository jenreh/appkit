# Generators

## Fields of a generator

| Field | Meaning |
| --- | --- |
| `model_id` | Unique id. `generator_registry.get()` expects it. |
| `model` | The provider's name for the model |
| `label` | The name users see |
| `processor_type` | Import path of the class |
| `api_key` | Stored encrypted |
| `base_url` | Address, if the class accepts one |
| `extra_config` | JSON. `on_azure` goes to the class, every other key goes to the provider's API. |
| `required_role` | Role a user needs to see the generator |
| `active` | Only active generators are loaded |

## The classes

All are in `appkit_imagecreator.backend.generators`.

| Class | Provider | `base_url` | `on_azure` |
| --- | --- | --- | --- |
| `openai.OpenAIImageGenerator` | GPT Image at OpenAI or Azure | Only used with `on_azure` | Yes |
| `nano_banana.NanoBananaImageGenerator` | Gemini image models | Must be empty | Must be left out |
| `google.GoogleImageGenerator` | Imagen | Must be empty | Must be left out |
| `black_forest_labs.BlackForestLabsImageGenerator` | FLUX at Black Forest Labs or Azure | Default `https://api.bfl.ai/v1/` | Yes |

The admin dialog does not offer `GoogleImageGenerator`, so a generator with it needs a row that you store in code, see below.

If you set `base_url` or `on_azure` for a Google class, the registry cannot create the generator. It then logs "Failed to instantiate generator" and leaves it out.

Useful keys for `extra_config`:

- OpenAI: `quality`, `output_format`, `moderation`, `background`, `input_fidelity`
- Nano Banana: `aspect_ratio`, `image_size`, `background`, `mime_type`

```json
{"on_azure": true, "quality": "medium", "output_format": "jpeg"}
```

Each provider improves prompts in its own way when `enhance_prompt` is set. Black Forest Labs has no text model, so its class uses OpenAI with the model from `ImageGeneratorConfig.openai_model`. It reads the secrets `mn-openai-api-key`, `mn-azure-api-key` and `mn-azure-endpoint`.

## Generate an image in code

```python
from appkit_imagecreator.backend.generator_registry import generator_registry
from appkit_imagecreator.backend.models import (
    GeneratedImageData,
    GenerationInput,
    ImageResponseState,
)


async def draw(prompt: str, roles: list[str]) -> list[GeneratedImageData]:
    generator = generator_registry.get("gpt-image-1-mini")
    required = generator.model.required_role
    if required and required not in roles:
        raise PermissionError(required)
    response = await generator.generate(
        GenerationInput(prompt=prompt, width=1024, height=1024, n=1)
    )
    if response.state == ImageResponseState.FAILED:
        raise RuntimeError(response.error)
    return response.generated_images
```

- `get()` raises a `ValueError` for an unknown id. `list_generators()` returns `id`, `label` and `required_role` of all.
- `response.enhanced_prompt` holds the improved prompt, if there is one.
- To edit images, call `generator.edit(input_data, [(image_bytes, "image/png")])`. A generator with `supports_edit=False` answers with `FAILED`.

## Write your own generator

Override the methods that start with `_perform`. The public methods catch their exceptions and turn them into `FAILED`, so let errors pass.

```python
import httpx2

from appkit_imagecreator.backend.models import (
    GenerationInput,
    ImageGenerator,
    ImageGeneratorResponse,
    ImageModel,
    ImageResponseState,
)


class ExampleImageGenerator(ImageGenerator):
    def __init__(
        self, model: ImageModel, api_key: str, base_url: str = "https://example.com"
    ) -> None:
        super().__init__(model=model, api_key=api_key, supports_edit=False)
        self._base_url = base_url

    async def _perform_generation(
        self, input_data: GenerationInput
    ) -> ImageGeneratorResponse:
        prompt = self._format_prompt(input_data.prompt, input_data.negative_prompt)
        async with httpx2.AsyncClient(timeout=120) as client:
            response = await client.post(
                f"{self._base_url}/images",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={"model": self.model.model, "prompt": prompt}
                | (self.model.config or {}),
            )
            response.raise_for_status()
        return ImageGeneratorResponse(
            state=ImageResponseState.SUCCEEDED,
            generated_images=[
                self._create_generated_image_data(response.content, "image/png")
            ],
        )
```

1. The constructor has to accept `model` and `api_key` by name. Accept `base_url` and `on_azure` only if administrators may set them.
2. For editing, set `supports_edit=True` and override `_perform_edit(input_data, reference_images)`. The images are pairs of bytes and content type.
3. Store a row with the import path as `processor_type`:

   ```python
   from appkit_commons.database.session import get_asyncdb_session
   from appkit_imagecreator.backend.generator_repository import generator_model_repo
   from appkit_imagecreator.backend.models import ImageGeneratorModel

   async with get_asyncdb_session() as session:
       await generator_model_repo.save(
           session,
           ImageGeneratorModel(
               model_id="example",
               model="example-1",
               label="Example",
               processor_type="my_app.images.ExampleImageGenerator",
               api_key=api_key,
           ),
       )
   await generator_registry.reload()
   ```

4. The admin dialog only offers the classes in `KNOWN_PROCESSORS` of `components/image_generator_dialogs.py`. Inside the package, add your class there. An app has to store the row itself, as above.
