# Admin page

```python
import reflex as rx

import appkit_mantine as mn
from appkit_assistant.components import (
    ai_models_table,
    mcp_servers_table,
    skills_table,
    system_prompt_editor,
)
from appkit_assistant.roles import ASSISTANT_USER_ROLE
from appkit_assistant.ui import files_admin_table
from appkit_user.authentication.components.components import requires_admin
from appkit_user.authentication.templates import authenticated_page

LABELS = {ASSISTANT_USER_ROLE.name: ASSISTANT_USER_ROLE.label}
ROLES = [{"value": ASSISTANT_USER_ROLE.name, "label": ASSISTANT_USER_ROLE.label}]


@authenticated_page(route="/admin/assistant", title="Assistant", admin_only=True)
def admin_page() -> rx.Component:
    return requires_admin(
        mn.stack(
            ai_models_table(LABELS, ROLES, load_on_mount=True),
            mcp_servers_table(LABELS, ROLES, load_on_mount=True),
            skills_table(LABELS, ROLES, load_on_mount=True),
            system_prompt_editor(),
            files_admin_table(),
        )
    )
```

The first argument, `role_labels`, maps role names to the text shown. The second, `available_roles`, fills the role select of the dialogs.

## The tables do not load by themselves

`load_on_mount` is `False` by default. `system_prompt_editor()` and `files_admin_table()` do not have the argument at all. Fire these events when the part becomes visible, for example in `on_load` or when a tab changes:

| Part | Event |
| --- | --- |
| `ai_models_table` | `AIModelAdminState.load_models_with_toast` |
| `mcp_servers_table` | `MCPServerState.load_servers_with_toast` |
| `skills_table` | `SkillAdminState.load_skill_models`, then `load_skills_with_toast` |
| `system_prompt_editor` | `SystemPromptState.load_versions` |
| `files_admin_table` | `FilesAdminState.load` |

```python
from appkit_assistant.state import FilesAdminState
from appkit_assistant.state.ai_model_admin_state import AIModelAdminState
from appkit_assistant.state.mcp_server_state import MCPServerState
from appkit_assistant.state.skill_admin_state import SkillAdminState
from appkit_assistant.state.system_prompt_state import SystemPromptState
```

[admin_assistant.py](https://github.com/jenreh/appkit/blob/main/appkit_demo/pages/assistant/admin_assistant.py) in the AppKit repository shows a page with tabs that loads each part once.

## Access

The states behind these tables only accept events from administrators. `requires_admin` around the page only hides it. When you write your own admin state, guard it on the server as well, with `@admin_state` on the class or `@requires_admin` on the handler from `appkit_user.authentication`.

## System prompt

Each save creates a version. The prompt is filled in with Python's `str.format`, and `{mcp_prompts}` is replaced by the prompts of the selected MCP servers. Double every other brace, as in `{{ "json": true }}`.

Saving clears the cached prompt in that server process. Other processes use the new version after five minutes at the latest.
