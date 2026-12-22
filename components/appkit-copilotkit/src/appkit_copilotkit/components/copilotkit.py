"""Reflex wrappers for the CopilotKit v2 React UI.

All components import from one local JSX module (``copilotkit_wrapper.jsx``),
which re-exports the CopilotKit chat components and adds the Python-driven
pieces (frontend tool bridge, agent context).
"""

from typing import Any, Literal

import reflex as rx
from reflex.components.component import NoSSRComponent
from reflex.event import EventHandler
from reflex.vars.base import Var

from appkit_a2ui.components import (
    a2ui_catalog_var,
    a2ui_loader_var,
    a2ui_maps_loader_var,
)
from appkit_a2ui.components.a2ui_surface import A2UI_LIB_DEPENDENCIES
from appkit_copilotkit.configuration import copilotkit_config
from appkit_copilotkit.constants import (
    AG_UI_CLIENT_VERSION,
    COPILOTKIT_VERSION,
    ZOD_VERSION,
)
from appkit_copilotkit.models import FrontendToolSpec

_WRAPPER = rx.asset("copilotkit_wrapper.jsx", shared=True)
# importable_path omits the ?v= content hash, which Vite would treat as an
# optimized-dep URL and cache immutably.
_WRAPPER_IMPORT = _WRAPPER.importable_path
# Declared here so it lands next to the wrapper, which it imports relatively.
_CARDS = rx.asset("copilotkit_cards.jsx", shared=True)
_CARDS_IMPORT = _CARDS.importable_path
_MEMORY = rx.asset("copilotkit_memory.jsx", shared=True)


def default_runtime_url(prefix: str | None = None) -> str:
    """Backend API URL plus the runtime prefix, without ``frontend_path``."""
    api_url = (rx.config.get_config().api_url or "").rstrip("/")
    return f"{api_url}{prefix or copilotkit_config().prefix}"


class CopilotKitBase(NoSSRComponent):
    """Shared library settings for every CopilotKit wrapper."""

    library = _WRAPPER_IMPORT
    lib_dependencies: list[str] = [
        f"@copilotkit/react-core@{COPILOTKIT_VERSION}",
        f"@ag-ui/client@{AG_UI_CLIENT_VERSION}",
        f"zod@{ZOD_VERSION}",
    ]


class CopilotKitProvider(CopilotKitBase):
    """Context provider; every chat component and hook must be inside it."""

    tag = "AppkitCopilotKitProvider"
    lib_dependencies: list[str] = list(
        dict.fromkeys([*CopilotKitBase.lib_dependencies, *A2UI_LIB_DEPENDENCIES])
    )

    runtime_url: Var[str]
    agent_id: Var[str]
    headers: Var[dict[str, str]]
    credentials: Var[Literal["include", "same-origin", "omit"]]
    properties: Var[dict[str, Any]]
    use_single_endpoint: Var[bool]
    enable_inspector: Var[bool]
    show_intelligence_indicator: Var[bool]
    a2ui_loader: Var[Any]
    a2ui_catalog: Var[dict[str, Any]]
    a2ui_load_maps: Var[Any]

    on_error: EventHandler[lambda error: [error]]
    """Receives ``{"code": str, "message": str}``."""

    @classmethod
    def create(cls, *children: Any, a2ui: bool = False, **props: Any) -> rx.Component:
        """``a2ui=True`` renders A2UI surfaces with the appkit Mantine catalog."""
        if a2ui:
            props.setdefault("a2ui_loader", a2ui_loader_var())
            props.setdefault("a2ui_catalog", a2ui_catalog_var())
            props.setdefault("a2ui_load_maps", a2ui_maps_loader_var())
        props.setdefault("runtime_url", default_runtime_url())
        props.setdefault("agent_id", copilotkit_config().default_agent_id)
        return super().create(*children, **props)


class _ChatBase(CopilotKitBase):
    agent_id: Var[str]
    thread_id: Var[str]
    labels: Var[dict[str, str]]
    input_mode: Var[str]


class CopilotChat(_ChatBase):
    """Inline chat panel."""

    tag = "CopilotChat"


class CopilotSidebar(_ChatBase):
    """Chat in a collapsible sidebar."""

    tag = "CopilotSidebar"

    is_modal_default_open: Var[bool]


class CopilotPopup(_ChatBase):
    """Chat in a floating popup."""

    tag = "CopilotPopup"

    is_modal_default_open: Var[bool]


class ThreadPreload(CopilotKitBase):
    """Loads threads before the user opens them, so that they show at once.

    Put it outside of anything that unmounts, such as tabs. It also loads the
    thread of an element with a ``data-preload-thread`` attribute as soon as
    the pointer is over it.
    """

    tag = "ThreadPreload"

    runtime_url: Var[str]
    agent_id: Var[str]
    thread_ids: Var[list[str]]
    is_new: Var[bool]
    """The threads have no messages yet, so there is nothing to wait for."""
    credentials: Var[Literal["include", "same-origin", "omit"]]

    @classmethod
    def create(cls, **props: Any) -> rx.Component:
        props.setdefault("runtime_url", default_runtime_url())
        props.setdefault("agent_id", copilotkit_config().default_agent_id)
        return super().create(**props)


class FrontendTools(CopilotKitBase):
    """Registers browser-side tools whose handlers are Reflex events.

    The handler of ``on_tool_call`` receives
    ``(tool_call_id, name, args, deadline_ms)`` and must finish with
    ``resolve_tool_call`` or ``reject_tool_call``. Events queued while the
    socket is down can arrive after the browser gave up on the call, so
    handlers should check ``tool_call_expired(deadline_ms)`` before they
    change state, and should be idempotent.
    """

    tag = "FrontendTools"

    tools: Var[list[dict[str, Any]]]
    timeout_ms: Var[int]

    on_tool_call: EventHandler[
        lambda tool_call_id, name, args, deadline_ms: [
            tool_call_id,
            name,
            args,
            deadline_ms,
        ]
    ]

    @classmethod
    def create(
        cls, tools: list[FrontendToolSpec] | Var | None = None, **props: Any
    ) -> rx.Component:
        if isinstance(tools, list):
            tools = [t.model_dump() for t in tools]
        props.setdefault("timeout_ms", int(copilotkit_config().tool_timeout_s * 1000))
        return super().create(tools=tools or [], **props)


class AgentContext(CopilotKitBase):
    """Read-only context the agent sees on every run (``useAgentContext``)."""

    tag = "AgentContext"

    description: Var[str]
    value: Var[Any]
