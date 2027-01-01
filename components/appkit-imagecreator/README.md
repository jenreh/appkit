# appkit-imagecreator

An image creator for Reflex apps. Users describe an image, choose a model, a style and a size, and get the result in their own gallery. They can also edit images by adding reference images.

![Image Creator](https://raw.githubusercontent.com/jenreh/appkit/refs/heads/main/components/appkit-imagecreator/docs/imagecreator.jpeg)

It supports these providers:

- OpenAI and Azure OpenAI (GPT Image)
- Google (Nano Banana and Imagen)
- Black Forest Labs, directly or through Azure (FLUX)

Administrators set up the models in the browser. Images are stored in the database, and only their owner can open them.

## Set it up

1. Install the package:

   ```bash
   uv add appkit-imagecreator
   ```

2. Add the settings to your configuration class. All of them are optional, and these are the defaults:

   ```python
   from appkit_commons.configuration.configuration import ApplicationConfig
   from appkit_imagecreator.configuration import ImageGeneratorConfig


   class AppConfig(ApplicationConfig):
       imagegenerator: ImageGeneratorConfig | None = None
   ```

   ```yaml
   app:
     imagegenerator:
       tmp_dir: ./uploaded_files
       cleanup_days_threshold: 60    # delete images older than this
       openai_model: gpt-4.1-mini    # improves prompts, only for Black Forest Labs
   ```

   Load the configuration before you import the modules below, because they read it during the import.

3. Create the tables. Copy these migrations from the AppKit repository in this order, and adjust their `down_revision`:

   - `2025_12_22_add_generated_images_table.py`
   - `2025_12_22_add_enhanced_prompt.py`
   - `2026_01_02_add_is_uploaded_field.py`
   - `2026_02_15_add_is_deleted_to_generated_images.py`
   - `2026_02_16_add_image_generator_models.py`
   - `2026_02_16_add_required_role_to_image_generator_.py`

4. Copy the preview pictures of the styles from [appkit_demo/assets/styles](https://github.com/jenreh/appkit/tree/main/appkit_demo/assets/styles) into the `assets` folder of your app.

5. Mount the image route:

   ```python
   from appkit_imagecreator.backend.image_api import router as image_api_router

   api_app.include_router(image_api_router)
   ```

6. Load the generators and start the cleanup job in the lifespan of your app:

   ```python
   from appkit_imagecreator.backend.generator_registry import generator_registry
   from appkit_imagecreator.backend.services.image_cleanup_service import (
       ImageCleanupService,
   )

   await generator_registry.initialize()
   scheduler.add_service(ImageCleanupService())
   ```

7. Build the page. It needs a signed-in user, so it uses the page template of [appkit-user](https://github.com/jenreh/appkit-user):

   ```python
   from appkit_imagecreator.pages import image_generator_page
   from appkit_imagecreator.roles import IMAGE_GEN_USER_ROLE
   from appkit_user.authentication.components.components import requires_role
   from appkit_user.authentication.templates import authenticated_page


   @authenticated_page(route="/image-gallery", title="Images")
   def image_gallery() -> rx.Component:
       return requires_role(image_generator_page(), role=IMAGE_GEN_USER_ROLE.name)
   ```

8. Register the roles in `appkit_imagecreator.roles.IMAGE_GENERATOR_ROLES` with your user management.

## Admin page

```python
from appkit_imagecreator.components.image_generator_table import (
    image_generators_table,
)
from appkit_user.authentication.components.components import requires_admin


@authenticated_page(
    route="/admin/image-generators", title="Image generators", admin_only=True
)
def image_generators_page() -> rx.Component:
    return requires_admin(image_generators_table())
```

To let administrators limit a generator to a role, pass the roles as `available_roles=[{"value": name, "label": label}]` and `role_labels={name: label}`.

Each generator has these fields:

| Field | Meaning |
| --- | --- |
| Model id | Unique id of the generator |
| Model | The provider's name for the model |
| Processor type | The class that calls the provider |
| API key | Stored encrypted in the database |
| Base URL | Address, for Azure or your own endpoint. Leave it empty for Google. |
| Extra config | JSON. `on_azure` selects Azure, every other key goes to the provider's API. |
| Required role | Only users with this role see the generator |

A change applies at once in the server process that saved it. Other processes use it after a restart.

> [!NOTE]
> The migrations add example models with the key `PLACEHOLDER`. Enter a real key, or switch them off.

## Use a generator in code

```python
from appkit_imagecreator.backend.generator_registry import generator_registry
from appkit_imagecreator.backend.models import GenerationInput, ImageResponseState

generator = generator_registry.get("gpt-image-1-mini")
response = await generator.generate(GenerationInput(prompt="A sunset over mountains"))
if response.state == ImageResponseState.FAILED:
    logger.error("No image: %s", response.error)
```

`generate()` and `edit()` do not raise. Each item in `response.generated_images` has either `image_bytes` or an `external_url`. The registry does not check the `required_role` of a generator, so check it before you call one for a user.

## Add a provider

Write a subclass of `ImageGenerator` from `appkit_imagecreator.backend.models`, and override `_perform_generation`. Override `_perform_edit` too if the provider can edit images. Then store a generator with the import path of your class as processor type.

To offer the class in the admin dialog, add it to `KNOWN_PROCESSORS` in `components/image_generator_dialogs.py`.

The [agent plugin](https://github.com/jenreh/appkit/blob/main/agent-plugin/skills/appkit-imagecreator/references/generators.md) has a complete example.

## Tests

```bash
uv run pytest -c pyproject.toml components/appkit-imagecreator/tests
```
