# Upgrade the assistant to 2.0

The chat of `appkit-assistant` was replaced by the new package `appkit-copilotkit-assistant`. `appkit-assistant` keeps the admin pages and their data. Models, MCP servers, skills, system prompts and saved prompts stay as they are.

## Before you start

- Back up the database.
- Check that your PostgreSQL server offers the pgvector extension: `SELECT * FROM pg_available_extensions WHERE name = 'vector';`

## Steps

1. Install the new package and set up the page, routes and cleanup job as its [README](https://github.com/jenreh/appkit/blob/main/components/appkit-copilotkit-assistant/README.md) describes.

2. Remove what no longer exists from your app:

   | Removed | Replacement |
   | --- | --- |
   | `Assistant.thread`, `composer`, `ThreadState` | `assistant_chat()` |
   | `Assistant.thread_list`, `ThreadListState` | `thread_list()` |
   | `ThreadListState.reset_on_logout` | `*forget_assistant()` |
   | `ThreadState.initialize()`, `ThreadListState.initialize()` | `load_assistant()` |
   | `file_manager()` | `files_admin_table()` |
   | `ModelManager`, processors, `ai_model_registry.initialize()` | not needed, models are read from the database |
   | `ai_model_registry.set_processor_decorator()` | `create_assistant_router(usage_hook=...)` |
   | routers `mcp_apps_api`, `mcp_a2ui_api` | part of `create_assistant_router()` |
   | `FileCleanupService` | `ExpiredFilesCleanup` |
   | `OpenAIClientService` | the client of your own app |

   Models that your app registered in code with `ModelManager` have no replacement. Add them in the admin page, or write a provider module.

3. Replace the settings `app.assistant.file_upload.*` with `app.copilotkit_assistant.files.*`. The old ones are ignored.

4. Run the migrations:

   ```bash
   task db:upgrade
   ```

5. Copy the old threads. Try it first, then run it:

   ```bash
   uv run appkit-copilotkit-assistant migrate-threads --dry-run
   ```

   ```bash
   uv run appkit-copilotkit-assistant migrate-threads
   ```

   You can repeat the command at any time. It skips threads that were copied before.

6. Delete the files that 1.x uploaded to OpenAI. They do not expire there, and the old cleanup job no longer exists. Each file is deleted with the key of the model it was uploaded for, so keep those models until this is done:

   ```bash
   uv run appkit-copilotkit-assistant delete-openai-files --dry-run
   ```

   ```bash
   uv run appkit-copilotkit-assistant delete-openai-files
   ```

7. If an MCP server uses OAuth and your app has a `frontend_path`, check the redirect address that you registered there. It now contains the path, for example `https://example.com/appkit/assistant/mcp/callback`.

## What changes for users

- Old threads keep their text, title and tools. Attachments are only shown by name, so users have to upload a file again to ask about it.
- Sending `/` inserts the text of a prompt into the message, where the user can still change it. Before, the short name was inserted.
- Deleting a question also deletes its answer. Deleting an answer keeps the question.
- Files can be used with every model, also after switching the model.

## Old data

The tables `assistant_thread` and `assistant_file_uploads` stay for one release as a backup. When a user deletes a thread or message, the old copy of that thread is emptied too.
