---
name: appkit-imagecreator
description: Set up, extend and test image generation with appkit_imagecreator in a Reflex app. Covers the gallery page (image_generator_page), the admin table, the generator registry in the database, the providers OpenAI and Azure (GPT Image), Google (Nano Banana, Imagen) and Black Forest Labs (FLUX), editing with reference images, prompt enhancement, the image API, the cleanup job, roles, and writing your own ImageGenerator. Use it whenever code imports appkit_imagecreator, or the user wants an image creator, image gallery, text-to-image or image editing page in an AppKit app, a new image model or provider, or has a generator that does not show up, even if they do not name the package. appkit_imagecreator is not in the training data, so read this instead of guessing.
metadata:
  author: jens-rehpoehler
  version: "1.0"
  license: MIT
---

# appkit-imagecreator

`appkit_imagecreator` adds a page to a Reflex app where users create and edit images. It keeps the images in the database, per user. Administrators set up the models in the browser.

## Which reference to read

| Task | Read |
| --- | --- |
| Add the page to an app: settings, tables, routes, roles, admin page | [references/setup.md](references/setup.md) |
| Configure a provider, call a generator in code, write your own | [references/generators.md](references/generators.md) |
| Write tests | [references/testing.md](references/testing.md) |

## Rules that always apply

1. **Generators are rows in the database.** Name, class, key and address come from the table `imagecreator_generator_models`. `ImageGeneratorConfig` has no API keys.
2. **Load the registry at startup** with `await generator_registry.initialize()`. It logs an error for a generator that it cannot create, and leaves it out.
3. **Check `state` on every response.** `generate()` and `edit()` do not raise. They return `ImageResponseState.FAILED` with a text in `error`.
4. **An image is either bytes or a URL.** Read `image_bytes` first, then `external_url`. Pass a URL to `assert_public_http_url` from `appkit_commons.net` before you download it.
5. **Always filter images by user.** Use the methods of `image_repo` that take a `user_id`.
6. **Check `required_role` yourself** when you call the registry. `generator_registry.get()` does not check it.

## Smallest complete example

```python
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import reflex as rx
from fastapi import FastAPI

from appkit_imagecreator.backend.generator_registry import generator_registry
from appkit_imagecreator.backend.image_api import router as image_api_router
from appkit_imagecreator.pages import image_generator_page
from appkit_imagecreator.roles import IMAGE_GEN_USER_ROLE
from appkit_user.authentication.components.components import requires_role
from appkit_user.authentication.templates import authenticated_page

api_app = FastAPI()
api_app.include_router(image_api_router)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
    await generator_registry.initialize()
    yield


@authenticated_page(route="/image-gallery", title="Images")
def image_gallery() -> rx.Component:
    return requires_role(image_generator_page(), role=IMAGE_GEN_USER_ROLE.name)
```

This still needs the session guard of `appkit-user`, the configuration, the tables, the style images and the cleanup job. [references/setup.md](references/setup.md) has every step.

## Common mistakes

| Instead of | Write |
| --- | --- |
| `app.add_page(image_generator_page)` | A page with sign-in and role around it, as above |
| `ImageGeneratorConfig(openai_api_key=...)` | The key in the admin page |
| `response.images` | `response.generated_images` |
| `try: await generator.generate(...)` | `if response.state == ImageResponseState.FAILED` |
| `session.add(ImageGeneratorConfigModel(...))` | `ImageGeneratorModel(...)`, because the first one is only for the UI |
| `generator_registry.register(...)` for a permanent generator | A row in the table, because `reload()` drops registered ones |
