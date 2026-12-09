"""pydantic-ai tools that let a model design chat cards from ``mn.*``.

``generative_ui_toolset()`` gives an agent two tools and the instructions
that explain them:

- ``describe_ui_components(names)``: props (type and doc) of components.
- ``render_ui(spec, summary)``: build a ``UINode`` spec into ``mn.*``
  components and answer with the card. A bad spec raises ``ModelRetry`` with
  the exact problem, so the model fixes it and tries again.

Register ``CardRenderSpec(name=GENERATIVE_UI_TOOL)`` with ``ck.card_renderers``
on the page to draw the cards.
"""

import logging
from typing import Any

from pydantic_ai import FunctionToolset, ModelRetry

from appkit_copilotkit.ui_catalog import COMMON_PROPS, UICatalog, default_catalog
from appkit_copilotkit.ui_spec import MAX_NODES, UINode, UISpecError, render_ui_card

logger = logging.getLogger(__name__)

GENERATIVE_UI_TOOL = "render_ui"
DESCRIBE_TOOL = "describe_ui_components"
MAX_DESCRIBE = 12

_GUIDE = """\
You can answer with interactive cards built from Mantine components. Call
`{render}` with a `spec` (a tree of nodes) and a one-line `summary` of the card.
The card appears in the chat and stays in the history; afterwards answer
with at most one short sentence, never repeat the card's content as text.

A node is {{"type": <component>, "props": {{...}}, "children": [...],
"action": {{...}}}}.
- `type` is a component name from the list below; props are snake_case and
  must be literal JSON values. Children are nodes or plain strings.
- Props that take a component (left_section, right_section, icon, label)
  may be a node too, e.g.
  {{"type": "icon", "children": ["euro"], "props": {{"size": 16}}}}.
  Icons are lucide icon names in kebab-case.
- Call `{describe}` with the component names you plan to use when you are not
  sure about their props (at most {max_describe} names per call).
- {common}
- Layout: start with a `card` (with_border, padding "md", radius "md") or a
  `stack`; use `group`, `simple_grid` and `stack` to arrange content.
- Charts (bar_chart, line_chart, area_chart, donut_chart, pie_chart, ...)
  need `data` rows, `data_key` and `series` [{{"name", "color"}}] (or `data`
  with name/value/color for pie/donut) and a height `h`.
- A `map` must sit in a `box` with a height (e.g. h 260); `center` is
  [longitude, latitude]. A pin is a `map.marker` (longitude, latitude) with
  a `marker.content` child (empty: default pin) and optionally a
  `marker.tooltip` or `marker.popup` child with text.
- Forms: give every input a unique `name` and a `label`; use default_value
  for prefilled values. Add a `button` with "action": {{"kind": "submit",
  "message": "<heading>"}}: a click sends all named values to you as the
  user's next message: "<heading>:" and one "- <label>: <value>" line
  per input. "action": {{"kind": "message", "message": "<text>"}}
  sends a fixed reply (quick replies, choices).
- No event props (on_click, on_change), no state, at most {max_nodes} nodes.

Components by library:
{overview}
"""


def generative_ui_instructions(catalog: UICatalog | None = None) -> str:
    """How to use the generative UI tools, with the catalog's components."""
    catalog = catalog if catalog is not None else default_catalog()
    return _GUIDE.format(
        render=GENERATIVE_UI_TOOL,
        describe=DESCRIBE_TOOL,
        max_describe=MAX_DESCRIBE,
        max_nodes=MAX_NODES,
        common=COMMON_PROPS,
        overview=catalog.overview(),
    )


def generative_ui_toolset(
    catalog: UICatalog | None = None, *, max_retries: int = 3
) -> FunctionToolset[Any]:
    """Tools (and their instructions) to design ``mn.*`` cards on the fly."""
    catalog = catalog if catalog is not None else default_catalog()

    def describe_ui_components(names: list[str]) -> dict[str, Any]:
        """Props (type and doc) of UI components, by catalog name.

        Args:
            names: Component names such as "card", "bar_chart", "map.marker".
        """
        return catalog.describe(names[:MAX_DESCRIBE])

    def render_ui(spec: UINode, summary: str) -> dict[str, Any]:
        """Show a card built from UI components in the chat.

        Args:
            spec: The root node of the card.
            summary: One line describing the card (what it shows or asks).
        """
        try:
            payload = render_ui_card(spec, summary, catalog)
        except UISpecError as exc:
            logger.debug("render_ui spec rejected: %s", exc)
            raise ModelRetry(f"The spec is invalid: {exc}") from exc
        logger.debug("render_ui built a card")
        return payload

    toolset: FunctionToolset[Any] = FunctionToolset(
        max_retries=max_retries,
        instructions=generative_ui_instructions(catalog),
    )
    toolset.add_function(describe_ui_components, name=DESCRIBE_TOOL)
    toolset.add_function(render_ui, name=GENERATIVE_UI_TOOL)
    return toolset
