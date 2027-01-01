# Set up the image creator

## 1. Install

```bash
uv add appkit-imagecreator
```

## 2. Settings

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

API keys do not belong here. Administrators enter them on the admin page, and the database stores them encrypted.

Load the configuration before you import the modules of the package. They read it from the service registry during the import.

## 3. Database tables

The package ships no migrations. Copy these from [alembic/versions](https://github.com/jenreh/appkit/tree/main/alembic/versions) of the AppKit repository, in this order, and adjust `down_revision`:

1. `2025_12_22_add_generated_images_table.py`
2. `2025_12_22_add_enhanced_prompt.py`
3. `2026_01_02_add_is_uploaded_field.py`
4. `2026_02_15_add_is_deleted_to_generated_images.py`
5. `2026_02_16_add_image_generator_models.py`
6. `2026_02_16_add_required_role_to_image_generator_.py`

The fifth one also adds example models with the key `PLACEHOLDER`. Enter a real key, or switch them off, on the admin page.

## 4. Style images

The page offers styles with a preview picture. Copy the folder [appkit_demo/assets/styles](https://github.com/jenreh/appkit/tree/main/appkit_demo/assets/styles) into the `assets` folder of your app.

## 5. Routes and jobs

```python
from appkit_imagecreator.backend.generator_registry import generator_registry
from appkit_imagecreator.backend.image_api import router as image_api_router
from appkit_imagecreator.backend.services.image_cleanup_service import (
    ImageCleanupService,
)

api_app.include_router(image_api_router)
```

In the lifespan of the app:

```python
await generator_registry.initialize()
scheduler.add_service(ImageCleanupService())
await scheduler.start()
```

- `GET /api/images/{image_id}` returns an image to its owner, and 404 to everyone else. Add `?content_disposition=attachment` for a download.
- The cleanup job runs every day at 03:07 UTC. It marks old images as deleted and clears their data.

## 6. Pages

The page for users is in [SKILL.md](../SKILL.md). The admin page:

```python
import reflex as rx

from appkit_imagecreator.components.image_generator_table import (
    image_generators_table,
)
from appkit_imagecreator.roles import IMAGE_GEN_GOOGLE_ROLE
from appkit_user.authentication.components.components import requires_admin
from appkit_user.authentication.templates import authenticated_page


@authenticated_page(
    route="/admin/image-generators", title="Image generators", admin_only=True
)
def image_generators_page() -> rx.Component:
    role = IMAGE_GEN_GOOGLE_ROLE
    return requires_admin(
        image_generators_table(
            role_labels={role.name: role.label},
            available_roles=[{"value": role.name, "label": role.label}],
        )
    )
```

`role_labels` maps role names to the text shown. `available_roles` fills the role select in the dialog.

A saved change reloads the registry in the process that handled it. Other server processes keep the old generators until they restart.

## 7. Roles

Give `IMAGE_GENERATOR_ROLES` from `appkit_imagecreator.roles` to your user management.

| Constant | Name | Meaning |
| --- | --- | --- |
| `IMAGE_GEN_USER_ROLE` | `image_generator` | For the page. You check it, as in the example. |
| `IMAGE_GEN_ADMIN_ROLE` | `image_gen_admin` | For your own admin checks |
| `IMAGE_GEN_GOOGLE_ROLE` | `image_gen_google` | To limit a generator to a group |
| `IMAGE_GEN_AZURE_ROLE` | `image_gen_azure` | To limit a generator to a group |

The page offers a generator with a `required_role` only to users with that role, and the server checks the role again before it creates an image.

## Limits of the page

Users can upload at most 5 files at once, 20 MB each, as JPEG, PNG or WebP, and use up to 8 reference images. The texts of the page are German.
