# Files, MCP servers and skills

## How a model sees a file

Files do not depend on the provider, so a file stays usable after the user switches the model. Before each request the server decides:

1. Images, and PDFs that the model can read, are sent as they are, up to `native_max_mb` and `native_pdf_max_pages`.
2. Text up to `inline_max_chars` is put into the request.
3. Longer text is announced by name, and the model reads it with the tools `search_files` and `read_file`.

A model without tools gets as much text as fits. Accepted types are pdf, png, jpeg, gif, webp, docx, xlsx, pptx, csv, md and txt. A client that uploads by itself has to send the header `X-Requested-With`.

## Search by meaning

Without an embedding model, files are searched by words only. Any OpenAI-compatible embedding endpoint works:

```yaml
app:
  assistant:
    files:
      embedding:
        model: text-embedding-3-small
        api_key: secret:openai-api-key
        dimensions: 1024
        # base_url: for another provider
        # texts_per_minute: a little below the limit of a free tier
```

After you change the model, embed all files again:

```bash
uv run appkit-assistant reindex-files
```

`texts_per_minute` counts for each server process, so divide the limit among them.

## Keep file contents elsewhere

By default the contents are encrypted in the database. For another place, implement the `BlobStore` protocol:

```python
from collections.abc import Collection
from uuid import UUID

from appkit_assistant.setup import create_assistant_router


class BucketStore:
    async def put(self, file_id: UUID, data: bytes) -> None: ...

    async def read(self, file_id: UUID) -> bytes | None: ...

    async def delete(self, file_ids: Collection[UUID]) -> None:
        """Unknown ids are no error."""


router = create_assistant_router(blobs=BucketStore())
```

Your store has to encrypt the contents itself. Extracted text stays in the database in any case. The search columns there are not encrypted, so someone with access to the database can learn which words a file contains.

## MCP servers

Administrators add servers on the admin page. Users then select them in the chat.

| Sign-in | Set |
| --- | --- |
| None | Only the address |
| Header | A JSON object, for example `{"Authorization": "Bearer <token>"}`. It is stored encrypted. |
| OAuth | Each user signs in once. The server redirects to `/assistant/mcp/callback`, with the app's `frontend_path` in front. |

- A role on a server limits who may select it.
- "Inject user id" sends the user's id in the header `x-user-id`. The MCP server may only rely on it if it also checks a token, because anyone can send that header.
- Servers can return A2UI surfaces and MCP apps, which the chat shows.

## Skills

A skill is a zip file with exactly one `SKILL.md`, at most 10 MB and 200 entries. Skills work with OpenAI and Gemini models. An administrator uploads them, releases them, and chooses the models for each one.

## Commands

Run them in the project folder, next to `.env` and `configuration/`.

| Command | Purpose |
| --- | --- |
| `appkit-assistant migrate-threads` | Copies threads of 1.x |
| `appkit-assistant delete-openai-files` | Deletes files that 1.x uploaded to OpenAI |
| `appkit-assistant reindex-files` | Embeds all files again |

The first two accept `--dry-run`. Use it first, because deleted files cannot be restored.
