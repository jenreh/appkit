# appkit-a2ui

Shared A2UI v1.0 support for AppKit: catalogs (the standard basic catalog and an
appkit Mantine catalog with charts, tables and a MapLibre map), streaming
compilation of A2UI Express, validation, model prompts, the user-action
messages, a FastMCP helper and the Mantine renderer (`AppkitA2uiSurface`).

Used by `appkit-copilotkit` (agent tools, `ck(..., a2ui=True)`) and
`appkit-assistant` (MCP extension `org.a2ui/ui`).

## FastMCP server (extra `fastmcp`, FastMCP 4)

```python
from fastmcp import FastMCP
from appkit_a2ui.fastmcp import a2ui_template, a2ui_tool, register_a2ui_actions

mcp = FastMCP("dash")
a2ui_template(mcp, "a2ui://dash", TEMPLATE_MESSAGES)  # layout, cached by the client


@a2ui_tool(mcp, resource_uri="a2ui://dash", surface_id="dash", name="dashboard")
def dashboard() -> dict:
    return {"title": "Sales"}  # bound to the surface as its data model


register_a2ui_actions(mcp, lambda action: [])  # a2ui_action / a2ui_error
```

Without the client capability `org.a2ui/ui` the tool returns plain text only.
The tool's text result is the JSON of the data, so clients that only see the
text (the assistant) can still bind it.
