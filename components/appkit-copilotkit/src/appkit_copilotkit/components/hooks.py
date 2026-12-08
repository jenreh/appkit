"""Hook-only CopilotKit components: suggestions, tool cards, state, run events.

Each renders nothing itself; it registers a CopilotKit hook inside the
provider. Place them as children of ``copilotkit_provider``.
"""

from typing import Any, Literal

import reflex as rx
from pydantic import BaseModel
from reflex.event import EventHandler
from reflex.vars.base import Var
from reflex_components_lucide.icon import LUCIDE_LIBRARY

from appkit_copilotkit.components.copilotkit import _CARDS_IMPORT, CopilotKitBase
from appkit_copilotkit.models import CardRenderSpec, HitlSpec, ToolRenderSpec
from appkit_mantine.base import MANTINE_VERSION, MantineComponentBase
from appkit_mantine.charts import MANTINE_CHARTS_LIBRARY, RECHARTS_LIBRARY


def _dump(specs: list[BaseModel] | Var | None) -> list[dict[str, Any]] | Var:
    if specs is None:
        return []
    if isinstance(specs, Var):
        return specs
    return [spec.model_dump() for spec in specs]


class ChatSuggestions(CopilotKitBase):
    """Static suggestion pills (``useConfigureSuggestions``).

    ``suggestions`` is a list of ``{"title": str, "message": str}``.
    """

    tag = "ChatSuggestions"

    suggestions: Var[list[dict[str, str]]]
    available: Var[
        Literal["before-first-message", "after-first-message", "always", "disabled"]
    ]
    agent_id: Var[str]


class DefaultToolRenderer(CopilotKitBase):
    """CopilotKit's built-in card for tool calls without a renderer."""

    tag = "DefaultToolRenderer"


class AgentStateSync(CopilotKitBase):
    """Two-way sync of the agent's shared state with a Reflex var.

    Agent-side changes (``STATE_SNAPSHOT``/``STATE_DELTA``) call
    ``on_state_change(state)``; changes of ``state`` are pushed with
    ``agent.setState`` and sent with the next run. Identical states are not
    echoed back.
    """

    tag = "AgentStateSync"

    agent_id: Var[str]
    state: Var[dict[str, Any]]

    on_state_change: EventHandler[lambda state: [state]]


class RunEvents(CopilotKitBase):
    """Run lifecycle of an agent as Reflex events.

    Payloads: ``{"thread_id", "run_id"}``, plus ``outcome`` for finished runs
    (``success``, ``interrupt`` or ``cancelled``) and ``message`` for errors.
    """

    tag = "RunEvents"

    agent_id: Var[str]

    on_run_started: EventHandler[lambda info: [info]]
    on_run_finished: EventHandler[lambda info: [info]]
    on_run_error: EventHandler[lambda info: [info]]


class _MantineCards(CopilotKitBase):
    """Cards drawn with ``@mantine/core``; mounts the app's MantineProvider."""

    lib_dependencies: list[str] = [
        *CopilotKitBase.lib_dependencies,
        f"@mantine/core@{MANTINE_VERSION}",
        f"@mantine/hooks@{MANTINE_VERSION}",
    ]

    @staticmethod
    def _get_app_wrap_components() -> dict[tuple[int, str], rx.Component]:
        return MantineComponentBase._get_app_wrap_components()  # noqa: SLF001


class ToolRenderers(_MantineCards):
    """Config-driven Mantine cards for tool calls in the chat.

    ``on_tool_call_rendered`` receives ``{"tool_call_id", "name", "status",
    "args", "result"}`` once per status change. It can fire again for the
    same call after a re-mount, so handlers must be idempotent.
    """

    tag = "ToolRenderers"

    renderers: Var[list[dict[str, Any]]]

    on_tool_call_rendered: EventHandler[lambda call: [call]]

    @classmethod
    def create(
        cls, renderers: list[ToolRenderSpec] | Var | None = None, **props: Any
    ) -> rx.Component:
        return super().create(renderers=_dump(renderers), **props)


class HumanInTheLoop(_MantineCards):
    """Approval cards: the agent calls the tool and waits for a button click.

    ``on_tool_call_rendered`` works as in ``ToolRenderers``; with status
    ``complete`` its ``result`` is the chosen option's value.
    """

    tag = "HumanInTheLoop"

    specs: Var[list[dict[str, Any]]]

    on_tool_call_rendered: EventHandler[lambda call: [call]]

    @classmethod
    def create(
        cls, specs: list[HitlSpec] | Var | None = None, **props: Any
    ) -> rx.Component:
        return super().create(specs=_dump(specs), **props)


class CardRenderers(_MantineCards):
    """Cards of ``mn.*`` components in the chat (see ``appkit_copilotkit.cards``).

    A tool returns ``card_payload(mn.card(...))``; the browser draws the same
    Mantine components (``@mantine/core``, ``@mantine/charts``, lucide icons,
    plain HTML) inside the message. The card is data in the tool result, so
    it stays in the chat history. ``on_tool_call_rendered`` works as in
    ``ToolRenderers``.
    """

    library = _CARDS_IMPORT
    tag = "CardRenderers"

    lib_dependencies: list[str] = [
        *_MantineCards.lib_dependencies,
        MANTINE_CHARTS_LIBRARY,
        RECHARTS_LIBRARY,
        LUCIDE_LIBRARY,
    ]

    renderers: Var[list[dict[str, Any]]]

    on_tool_call_rendered: EventHandler[lambda call: [call]]

    @classmethod
    def create(
        cls, renderers: list[CardRenderSpec] | Var | None = None, **props: Any
    ) -> rx.Component:
        return super().create(renderers=_dump(renderers), **props)
