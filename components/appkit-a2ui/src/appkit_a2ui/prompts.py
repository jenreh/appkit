"""Compact system prompt that teaches a model to write A2UI Express specs."""

from collections.abc import Mapping, Sequence

from a2ui.core import CatalogApi
from a2ui.inference_formats import ExpressFormat

from appkit_a2ui.catalogs import resolve_catalogs
from appkit_a2ui.constants import (
    APPKIT_MANTINE_CATALOG_ID,
    BASIC_CATALOG_ID,
)
from appkit_a2ui.streaming import SpecFormat

_INTRO = """\
# A2UI: render rich UI instead of long text
Use `render_a2ui(surface_id, catalog_id, spec)` to show dashboards, forms, \
comparisons, maps and other interactive UI. Answer with a short sentence \
outside the tool; do not describe the UI in prose. Use `update_a2ui_data` to \
change data of an existing surface (a new `$/path` value) without redrawing it.

Pick `catalog_id` from the catalogs below. Reuse a `surface_id` to replace \
that surface.

## Writing the spec (A2UI Express)
- Write `root = Component(...)` FIRST, then each child on its own line, so \
the UI appears while you write. Children are referenced by variable name.
- One statement per line: `name = Component(positional args)`. Optional \
arguments may be skipped with `_`. Never pass `null`.
- Strings use double quotes, e.g. "text". Lists `[a, b]`, maps `{key: value}`.
- Put data in the data model: `$/sales = [{region: "EMEA", rev: 12}]`, then \
bind with `$/sales`. Two-way inputs bind a path, e.g. `TextInput("Name", $/form/name)`.
- Buttons need an action: `Event("name", {key: $/path}, userMessage="...")`. The \
user's click comes back to you as a message; answer it with `update_a2ui_data` \
or another `render_a2ui`.
- Layouts fill the full width. For forms or single cards, wrap them in a \
Stack with `maxWidth` (about 480-560) so the form stays narrow; dashboards \
and maps stay full width.
- Keep specs compact: no more than ~60 components.
"""

_EXAMPLES: Mapping[str, str] = {
    APPKIT_MANTINE_CATALOG_ID: """\
Example (catalog Mantine):
render_a2ui("sales", "<mantine id>", spec='''
root = Stack([title, kpis, chart])
title = Title("Q3 sales", 2)
kpis = SimpleGrid([k1, k2], 2)
k1 = Stat("Revenue", "$4.2M", "+12%", "up")
k2 = Stat("Orders", "1,204", "-3%", "down")
$/sales = [{region: "EMEA", rev: 120}, {region: "APAC", rev: 90}]
chart = BarChart($/sales, "region", [{name: "rev", label: "Revenue"}])
''')
""",
    BASIC_CATALOG_ID: """\
Example (basic catalog):
render_a2ui("hello", "<basic id>", spec='''
root = Column([t, b])
t = Text("Hello")
b = Button(label, "primary", Event("go"))
label = Text("Go")
''')
""",
}


def build_a2ui_prompt(
    catalog_ids: Sequence[str] | None = None,
    *,
    fmt: SpecFormat = "express",
    components: Mapping[str, Sequence[str]] | None = None,
) -> str:
    """Build the system prompt for ``catalog_ids`` (default: all bundled)."""
    catalogs = resolve_catalogs(catalog_ids, components)
    sections = [_INTRO]
    if fmt == "json":
        sections.append(
            "If Express fails twice, send the spec as a JSON array of A2UI v1.0 "
            "messages (createSurface, updateComponents, updateDataModel)."
        )
    pruned = components or {}
    sections.extend(_catalog_section(c, c.id not in pruned) for c in catalogs)
    return "\n".join(sections)


def _catalog_section(catalog: CatalogApi, with_example: bool) -> str:
    fmt = ExpressFormat([catalog], surface_id="surface")
    body = fmt.prompt_generator.generate_catalog_instructions()
    example = _EXAMPLES.get(catalog.id, "") if with_example else ""
    example = example.replace("<mantine id>", catalog.id).replace(
        "<basic id>", catalog.id
    )
    return f"\n## Catalog `{catalog.id}`\n{body}\n{example}"
