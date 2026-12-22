# appkit-assistant

The administration and the shared data of the AppKit assistant. The chat itself is in [`appkit-copilotkit-assistant`](../appkit-copilotkit-assistant), which uses this package.

> [!IMPORTANT]
> Version 2.0 no longer contains a chat. If you use 1.x, read the [upgrade guide](https://github.com/jenreh/appkit/blob/main/docs/upgrade-assistant-2.md).

## What it contains

- **Models:** name, provider, key, address, role and abilities of each model
- **MCP servers:** address, headers, sign-in with OAuth and role of each server
- **Skills:** upload and release of skills for OpenAI and Gemini models
- **System prompt:** an editor with versions
- **Saved prompts:** the editor for the `/` prompts of the users
- **Data:** the tables, repositories and roles of all this

API keys, headers, tokens and OAuth secrets are encrypted in the database.

## Admin page

```python
from appkit_assistant.components import (
    ai_models_table,
    mcp_servers_table,
    skills_table,
    system_prompt_editor,
)


def admin_page() -> rx.Component:
    return mn.stack(
        ai_models_table(),
        mcp_servers_table(),
        skills_table(),
        system_prompt_editor(),
    )
```

The states behind these tables only accept events from administrators.

Import `appkit_assistant.pages` in your app as well. It adds the page `/assistant/mcp/callback`, which completes the sign-in to an MCP server.

## Settings

```yaml
app:
  assistant:
    default_model: gpt-5-mini  # selected first; empty means the first model
```

Register the roles in `appkit_assistant.roles.ASSISTANT_ROLES` with your user management. They decide who may use the assistant, upload files and search the web.
