# Set up the assistant

## 1. Install

```bash
uv add appkit-assistant
```

The app also needs `appkit-user` with its session guard, because every route of the assistant requires a signed-in user.

## 2. Settings

Add the fields to the app's configuration class:

```python
from appkit_assistant.configuration import AssistantConfig
from appkit_commons.configuration.configuration import ApplicationConfig
from appkit_copilotkit.configuration import CopilotKitConfig


class AppConfig(ApplicationConfig):
    assistant: AssistantConfig | None = None
    copilotkit: CopilotKitConfig | None = None
```

```yaml
app:
  copilotkit:
    conversation_store: database
  assistant:
    default_model: ""   # model_id selected first; empty means the first one
    files:
      retention_days: 30
```

The settings under `files`, with their defaults:

| Setting | Default | Meaning |
| --- | --- | --- |
| `max_file_size_mb` | 50 | Largest upload |
| `max_files_per_thread` | 10 | Files in one thread |
| `retention_days` | 30 | Age at which the cleanup job deletes files |
| `cleanup_interval_minutes` | 60 | How often the job runs |
| `extraction_timeout_s` | 60 | Time to read the text of a file |
| `max_text_chars` | 2000000 | Text kept of one file |
| `native_max_mb` | 20 | Images and PDFs sent as they are, per request |
| `native_pdf_max_pages` | 30 | Longer PDFs are searched instead |
| `inline_max_chars` | 20000 | Text put into a request in full |
| `embedding` | not set | See [files-and-mcp.md](files-and-mcp.md) |

## 3. Database tables

The package ships no migrations. Copy them from [alembic/versions](https://github.com/jenreh/appkit/tree/main/alembic/versions) of the AppKit repository, and adjust `down_revision`. Do not use Alembic's `--autogenerate`.

- `2026_12_09_add_copilotkit_conversations.py` holds the threads.
- `2026_12_22_add_assistant_files.py` holds the files. It needs PostgreSQL with the pgvector extension.
- An app that never had appkit-assistant also needs the tables of the admin data: models, MCP servers and their tokens, skills, system prompts and user prompts. Several older migrations build them step by step, so the shortest way is one new migration with the final columns of `appkit_assistant.backend.database.models`.

## 4. Routes and cleanup job

```python
from appkit_assistant.files.cleanup import ExpiredFilesCleanup
from appkit_assistant.pages import mcp_oauth_callback_page  # noqa: F401
from appkit_assistant.setup import assistant_files, create_assistant_router

api_app.include_router(create_assistant_router())
```

In the lifespan of the app, after the router exists:

```python
scheduler.add_service(ExpiredFilesCleanup(assistant_files()))
await scheduler.start()
```

The router serves `/api/assistant/chat` and `/api/assistant/files`. Importing `mcp_oauth_callback_page` adds the page `/assistant/mcp/callback`, where users return after they sign in to an MCP server.

`create_assistant_router` accepts:

| Argument | Purpose |
| --- | --- |
| `store` | Where threads are kept. The default is the store of `app.copilotkit`. |
| `blobs` | Where file contents are kept, see [files-and-mcp.md](files-and-mcp.md) |
| `usage_hook` | Counts tokens, see [models.md](models.md) |

## 5. Page

See the example in [SKILL.md](../SKILL.md). The parts come from `appkit_assistant.ui`:

| Function | Use |
| --- | --- |
| `assistant_chat(welcome_message=, suggestions=, **props)` | The chat. Props go to its outer box. |
| `thread_list(**props)` | The user's threads |
| `load_assistant()` | A list of events for `on_load` |
| `forget_assistant()` | A list of events for the logout button. It removes the data from the browser session. |
| `files_admin_table()` | Admin table of all files |

## 6. Roles

Give `ASSISTANT_ROLES` from `appkit_assistant.roles` to your user management. The most important ones:

| Constant | Allows |
| --- | --- |
| `ASSISTANT_USER_ROLE` | Using the assistant. All chat routes check it. |
| `ASSISTANT_WEB_SEARCH_ROLE` | Web search |
| `ASSISTANT_FILE_UPLOAD_ROLE` | Uploading files |
| `ASSISTANT_BASIC_MODELS_ROLE`, `ASSISTANT_ADVANCED_MODELS_ROLE`, `ASSISTANT_PERPLEXITY_MODEL_ROLE` | Models that an administrator ties to these roles |

`ASSISTANT_ROLES` does not contain `ASSISTANT_ADMIN_AI_MODELS_ROLE`. Add it yourself if you use it.

## Texts

The texts of the page are German and live in `appkit_assistant/texts.py`. There is no setting for another language.
