# appkit-assistant

The AI assistant of AppKit. It is a chat page with threads, tools, files and saved prompts for Reflex apps.

It combines three parts:

- [CopilotKit](https://www.copilotkit.ai/) draws the chat in the browser.
- [pydantic-ai](https://ai.pydantic.dev/) runs the agent on the server, for every model provider.
- [A2UI](https://a2ui.org/) lets a model or an MCP server show forms and dashboards in the chat.

Administrators choose the models, MCP servers, skills and system prompt in the [admin tables](#admin-page). A change there applies to the next message, without a restart. With several server processes, a new system prompt can take five minutes to reach all of them.

> [!IMPORTANT]
> Version 2.0 replaces the chat of 1.x. If you use 1.x, read the [upgrade guide](https://github.com/jenreh/appkit/blob/main/docs/upgrade-assistant-2.md).

## Set it up

1. Install the package:

   ```bash
   uv add appkit-assistant
   ```

2. Keep threads in the database, because the assistant lists them there:

   ```yaml
   app:
     copilotkit:
       conversation_store: database
   ```

3. Create the tables. Copy these migrations from the AppKit repository and adjust their `down_revision`. An app that never had the assistant also needs the tables of `appkit_assistant.backend.database.models`, for models, MCP servers, skills and prompts:

   - `2026_12_09_add_copilotkit_conversations.py`
   - `2026_12_22_add_assistant_files.py`

   The second one needs PostgreSQL with the [pgvector](https://github.com/pgvector/pgvector) extension. If the database user may not create extensions, let an administrator run `CREATE EXTENSION vector` first.

4. Mount the routes and the cleanup job:

   ```python
   from appkit_assistant.pages import mcp_oauth_callback_page  # noqa: F401
   from appkit_assistant.files.cleanup import ExpiredFilesCleanup
   from appkit_assistant.setup import (
       assistant_files,
       create_assistant_router,
   )

   api_app.include_router(create_assistant_router())
   scheduler.add_service(ExpiredFilesCleanup(assistant_files()))
   ```

5. Build the page:

   ```python
   from appkit_assistant.ui import (
       assistant_chat,
       load_assistant,
       thread_list,
   )


   @authenticated(route="/assistant", title="Assistant", on_load=load_assistant())
   def assistant_page() -> rx.Component:
       return mn.group(
           mn.box(thread_list(), w="248px"),
           assistant_chat(welcome_message="Hallo!", flex="1"),
           h="100vh",
           wrap="nowrap",
       )
   ```

   Add `*forget_assistant()` to the events of your logout button, so that nothing stays in the browser session.

6. Register the roles in `appkit_assistant.roles.ASSISTANT_ROLES` with your user management. They decide who may use the assistant, upload files and search the web.

## Admin page

```python
from appkit_assistant.components import (
    ai_models_table,
    mcp_servers_table,
    skills_table,
    system_prompt_editor,
)
from appkit_assistant.ui import files_admin_table


def admin_page() -> rx.Component:
    return mn.stack(
        ai_models_table(load_on_mount=True),
        mcp_servers_table(load_on_mount=True),
        skills_table(load_on_mount=True),
        system_prompt_editor(),
        files_admin_table(),
    )
```

The last two parts have no `load_on_mount`. Fire `SystemPromptState.load_versions` and `FilesAdminState.load` when the page opens. To let administrators choose roles in the dialogs, pass `role_labels` and `available_roles` to the three tables.

| Part | What administrators do there |
| --- | --- |
| Models | Set name, provider, key, address, role and abilities of each model |
| MCP servers | Set address, headers, sign-in with OAuth and role of each server |
| Skills | Upload and release skills for OpenAI and Gemini models |
| System prompt | Edit it, with versions |
| Files | See the uploaded files of all users |

The states behind these tables only accept events from administrators. API keys, headers, tokens and OAuth secrets are encrypted in the database.

The import of `appkit_assistant.pages` in step 4 adds the page `/assistant/mcp/callback`, which completes the sign-in to an MCP server.

## Settings

All settings are optional. These are the defaults:

```yaml
app:
  assistant:
    default_model: ""           # id of the model selected first; empty means the first one
    files:
      max_file_size_mb: 50
      max_files_per_thread: 10
      retention_days: 30
      cleanup_interval_minutes: 60
      extraction_timeout_s: 60
      max_text_chars: 2000000     # text kept of one file
      native_max_mb: 20           # images and PDFs sent as they are, per request
      native_pdf_max_pages: 30    # longer PDFs are searched instead
      inline_max_chars: 20000     # file text put into a request in full
```

Without an embedding model, files are searched by words only. To search by meaning too, name any OpenAI-compatible embedding model:

```yaml
      embedding:
        model: text-embedding-3-small
        api_key: secret:openai-api-key
        dimensions: 1024
```

After you change the embedding model, run `appkit-assistant reindex-files`.

If your provider limits the texts per minute, as free tiers do, set `texts_per_minute` a little below that limit, so that searches still get through. A file with more passages is then stored at once and searched by words, and gets its vectors in the background. After a restart, the cleanup job continues that work. The limit counts for each server process: with several processes, divide it among them.

## Models with a free tier

An administrator sets up models in the admin UI. These providers can be used without paying. The limits are as of December 2026 and change often:

| Provider | `processor_type` | Free use | To set |
| --- | --- | --- | --- |
| Google Gemini | `gemini` | Limits differ for each model | API key |
| Groq | `groq` | Limits differ for each model | API key |
| OpenRouter | `openrouter` | 50 requests a day for models ending in `:free` | API key |
| Z.ai | `zai` | GLM 4.7 Flash and GLM 4.6V Flash | API key |
| Cloudflare Workers AI | `cloudflare` | 10,000 neurons a day | API token, and the base URL `https://api.cloudflare.com/client/v4/accounts/<account id>/ai/v1` |
| SambaNova | `sambanova` | 20 requests a day for each model | API key |
| Cohere | `cohere` | 1,000 calls a month, for evaluation only | Trial key |
| Ollama | `ollama` | No limit, runs on your own hardware | Base URL, if not `http://localhost:11434/v1` |

Free tiers may use your input for training. Check the terms of a provider before users send it confidential text.

## How files work

Files do not depend on the model provider. The server stores each file encrypted, extracts its text and builds a search index. Before each request it decides how the model gets to see a file:

1. Images, and PDFs that the model can read, are sent as they are.
2. Short text is put into the request.
3. Longer text is announced by name. The model reads it with the tools `search_files` and `read_file`.

This is why a file stays usable when the user switches the model. A model without tools gets as much text as fits, and the user is told when text was left out.

The contents, names and text of files are encrypted. The columns for the search are not, because PostgreSQL must be able to read them. Someone with access to the database can learn which words a file contains.

To keep file contents outside the database, implement the `BlobStore` protocol in `files/blob_store.py` and pass it as `create_assistant_router(blobs=...)`.

## Count the usage

```python
from appkit_assistant.chat.usage import RunUsageReport


async def count(report: RunUsageReport) -> None: ...


create_assistant_router(usage_hook=count)
```

The hook is called after each run of a model that has tracking enabled in the admin page.

## Commands

Run them in the project folder, next to `.env` and `configuration/`.

| Command | Purpose |
| --- | --- |
| `appkit-assistant migrate-threads` | Copies the threads of appkit-assistant 1.x |
| `appkit-assistant delete-openai-files` | Deletes the files that 1.x uploaded to OpenAI |
| `appkit-assistant reindex-files` | Embeds all files again |

The first two accept `--dry-run`, which only counts.

## Structure

| Folder | Responsibility |
| --- | --- |
| `chat/` | Turns the user's selection into a checked run plan; providers, MCP, threads |
| `files/` | Upload, text extraction, storage, search |
| `backend/` | Tables, repositories and services of the admin data |
| `components/` | The admin tables and the chat component |
| `state/`, `ui/` | The states of both, and the parts of the chat page |

`tests/test_architecture.py` enforces these rules:

- Only `chat/providers/` imports the SDK of a provider. The one exception is `backend/services/skill_service.py`, which uploads skills to OpenAI.
- `files/` does not know `chat/`.
- The backend does not import the page. It sends codes, and `texts.py` holds the German texts.

A provider with an OpenAI-compatible chat endpoint needs only an entry in `COMPATIBLE` in `chat/providers/compatible.py`, and one in `PROVIDER_TYPES`. For any other provider, write a module in `chat/providers/`, then add it to `PROVIDERS` there and to `PROVIDER_TYPES` in `chat/models.py`.

## Keep the page fast

- A Reflex event that is not a background task keeps all later clicks waiting. Read and write the database in `@rx.event(background=True)` handlers, outside of `async with self`.
- `bridge.OPENING` holds the clicked thread in the browser, so the chat changes before the server answers. An event that opens a thread has to return `thread_opened(thread_id)`.

## Limits

- Running answers are tracked in memory. With several server processes, a user has to reach the same process each time (sticky sessions).
- Scanned PDFs without text cannot be searched. A model that reads PDFs still sees them.
- Skills work with OpenAI and Gemini models.

## Tests

```bash
uv run pytest -c pyproject.toml components/appkit-assistant/tests
```

The tests of the search index need PostgreSQL with pgvector and are skipped without it. Name an empty database for them, because they drop and create the file tables:

```bash
export APPKIT_TEST_POSTGRES_URL='postgresql+psycopg://user:password@localhost/files_test'
```
