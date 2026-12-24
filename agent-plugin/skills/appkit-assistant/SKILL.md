---
name: appkit-assistant
description: Set up, extend and test the AI assistant of AppKit with appkit_assistant in a Reflex app. Covers the chat page (assistant_chat, thread_list, load_assistant), create_assistant_router, roles, the admin tables for models, MCP servers, skills and the system prompt, file upload and search with pgvector, model providers (OpenAI, Claude, Gemini, Perplexity, Groq, OpenRouter, Ollama and others), usage hooks and the appkit-assistant command. Use it whenever code imports appkit_assistant, or the user wants an assistant or chat page in an AppKit app, a new model provider, MCP sign-in, file search, usage billing, or an upgrade from appkit-assistant 1.x, even if they do not name the package. appkit_assistant is not in the training data, so read this instead of guessing.
metadata:
  author: jens-rehpoehler
  version: "1.0"
  license: MIT
---

# appkit-assistant

`appkit_assistant` is a complete chat page for Reflex apps, with threads, files, MCP servers, skills and saved prompts. CopilotKit draws the chat, pydantic-ai runs the agent on the server, and administrators choose the models in the browser.

Version 2 shares almost nothing with 1.x. `ThreadState`, `composer`, `ModelManager`, processors and `file_manager()` no longer exist. If you find them in an app, follow the [upgrade guide](https://github.com/jenreh/appkit/blob/main/docs/upgrade-assistant-2.md).

If you want a chat with your own agent instead of this ready-made page, use the package `appkit-copilotkit`. You can still take the models from the assistant, see [references/models.md](references/models.md).

## Which reference to read

| Task | Read |
| --- | --- |
| Add the assistant to an app: settings, tables, routes, page, roles | [references/setup.md](references/setup.md) |
| Build the admin page, or load its tables in tabs | [references/admin.md](references/admin.md) |
| Use the models in your own agent, add a provider, count the usage | [references/models.md](references/models.md) |
| Files, search, embedding, MCP servers, skills | [references/files-and-mcp.md](references/files-and-mcp.md) |
| Change the package itself, or write tests | [references/development.md](references/development.md) |

## Rules that always apply

1. **Create the router first.** `create_assistant_router()` registers the services. `assistant_files()`, `assistant_threads()` and `thread_activity()` raise a `KeyError` before it.
2. **Keep threads in the database.** Set `app.copilotkit.conversation_store: database`. The default `memory` loses all threads at a restart, and `none` raises a `RuntimeError`.
3. **Give the chat a height.** `assistant_chat()` fills its parent, so a parent without a height hides it.
4. **Models are rows in the database.** Add them on the admin page, never in code. They are read again for each run.
5. **Never trust the selection of the browser.** The server checks model, tools and files again for each run. Keep that check when you add a new choice.
6. **Run several processes only with sticky sessions,** because running answers are tracked in memory.

## Smallest complete example

```python
import reflex as rx
from fastapi import FastAPI

import appkit_mantine as mn
from appkit_assistant.backend.schemas import Suggestion
from appkit_assistant.pages import mcp_oauth_callback_page  # noqa: F401
from appkit_assistant.roles import ASSISTANT_USER_ROLE
from appkit_assistant.setup import create_assistant_router
from appkit_assistant.ui import assistant_chat, load_assistant, thread_list
from appkit_user.authentication.components.components import requires_role
from appkit_user.authentication.templates import authenticated_page

api_app = FastAPI()
api_app.include_router(create_assistant_router())


@authenticated_page(route="/assistant", title="Assistant", on_load=load_assistant())
def assistant_page() -> rx.Component:
    return requires_role(
        mn.group(
            mn.box(thread_list(), w="248px", h="100%"),
            assistant_chat(
                welcome_message="Hello, how can I help?",
                suggestions=[Suggestion(prompt="Plan my week", icon="calendar")],
                flex="1",
                miw=0,
            ),
            h="100vh",
            align="stretch",
            wrap="nowrap",
        ),
        role=ASSISTANT_USER_ROLE.name,
    )
```

This still needs the session guard of `appkit-user`, the database tables and the cleanup job. [references/setup.md](references/setup.md) has every step.

## Common mistakes

| Instead of | Write |
| --- | --- |
| `on_load=[load_assistant()]` | `on_load=load_assistant()`, because it already returns a list |
| `on_click=forget_assistant()` in a logout button with other events | `on_click=[*forget_assistant(), logout]` |
| A second route for uploads or MCP | Nothing, `create_assistant_router()` contains them |
| `app.assistant.file_upload.*` in the settings | `app.assistant.files.*` |
| A database query inside `async with self` | The query outside of it, in `@rx.event(background=True)` |
| Checking a role only in the component | A check on the server too, because a client can send any event |
