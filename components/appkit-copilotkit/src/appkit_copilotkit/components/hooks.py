"""Hook-only CopilotKit components: suggestions, tool cards, state, run events.

Each renders nothing itself; it registers a CopilotKit hook inside the
provider. Place them as children of ``copilotkit_provider``.
"""

import json
from typing import Any, Literal

import reflex as rx
from pydantic import BaseModel
from reflex.event import EventHandler
from reflex.vars.base import Var
from reflex_components_lucide.icon import LUCIDE_LIBRARY

from appkit_copilotkit.cards import library_key
from appkit_copilotkit.components.copilotkit import _CARDS_IMPORT, CopilotKitBase
from appkit_copilotkit.models import CardRenderSpec, HitlSpec, ToolRenderSpec
from appkit_copilotkit.ui_catalog import UICatalog, default_catalog
from appkit_mantine.base import MANTINE_VERSION, MantineComponentBase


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
    (``success``, ``interrupt`` or ``cancelled``), and ``code`` and ``message`` for
    errors. ``code`` is empty when the request itself failed.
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


def _import_path(library: str) -> str:
    """What ``import()`` loads: the package without version, or the asset."""
    return library if library.startswith("$/") else library_key(library)


def card_components_var(catalog: UICatalog | None = None) -> Var:
    """JS object ``{library_key: () => import(library)}`` of the catalog.

    The browser loads a library only when a card uses it (charts, dates, the
    map), and then has every component of it, also one that is only used
    inside a ``create``. (Static ``import * as`` cannot be used: Reflex
    merges it into the named import of the same package.)
    """
    catalog = catalog if catalog is not None else default_catalog()
    entries = [
        f"{json.dumps(library_key(library))}: "
        f"() => import({json.dumps(_import_path(library))})"
        for library in catalog.libraries()
    ]
    return Var(_js_expr="({" + ", ".join(entries) + "})", _var_type=dict[str, Any])


def _npm_packages(catalog: UICatalog) -> list[str]:
    """Catalog libraries to install (``import()`` alone installs nothing)."""
    return [
        library
        for library in catalog.libraries()
        if not library.startswith("$/") and library != "react"
    ]


class CardRenderers(_MantineCards):
    """Cards of ``mn.*`` components in the chat (see ``appkit_copilotkit.cards``).

    A tool returns ``card_payload(mn.card(...))`` (or a model calls
    ``render_ui``, see ``appkit_copilotkit.ui_tools``); the browser draws the
    same Mantine components inside the message. Every library of the
    ``UICatalog`` (all ``mn.*`` components: charts, dates, maps, ...) is
    loaded. Inputs with a ``name`` are collected, and buttons with a
    ``card_action`` send them (or a fixed text) to the agent ``agent_id``
    (default: the chat's agent). The card is data in the tool result, so it
    stays in the chat history. ``on_tool_call_rendered`` works as in
    ``ToolRenderers``.
    """

    library = _CARDS_IMPORT
    tag = "CardRenderers"

    renderers: Var[list[dict[str, Any]]]
    components: Var[dict[str, Any]]
    agent_id: Var[str]

    on_tool_call_rendered: EventHandler[lambda call: [call]]

    @classmethod
    def create(
        cls,
        renderers: list[CardRenderSpec] | Var | None = None,
        catalog: UICatalog | None = None,
        **props: Any,
    ) -> rx.Component:
        catalog = catalog if catalog is not None else default_catalog()
        component = super().create(
            renderers=_dump(renderers),
            components=card_components_var(catalog),
            **props,
        )
        component.lib_dependencies = list(
            dict.fromkeys(
                [
                    *cls.lib_dependencies,
                    *_npm_packages(catalog),
                    *catalog.lib_dependencies(),
                    LUCIDE_LIBRARY,
                ]
            )
        )
        component._catalog_code = catalog.custom_code()  # noqa: SLF001
        return component

    def add_custom_code(self) -> list[str]:
        return list(getattr(self, "_catalog_code", []))
