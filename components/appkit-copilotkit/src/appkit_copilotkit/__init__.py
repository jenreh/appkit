"""CopilotKit v2 React UI for Reflex, backed by a Python AG-UI runtime."""

from typing import TYPE_CHECKING

from appkit_copilotkit.bridge import (
    reject_tool_call,
    resolve_tool_call,
    tool_call_expired,
)
from appkit_copilotkit.constants import COPILOTKIT_VERSION, DEFAULT_PREFIX
from appkit_copilotkit.cards import CardError, card_action, card_payload, is_card
from appkit_copilotkit.models import (
    CardRenderSpec,
    FrontendToolSpec,
    HitlOption,
    HitlSpec,
    ToolRenderSpec,
)
from appkit_copilotkit.ui_catalog import UICatalog, default_catalog
from appkit_copilotkit.ui_spec import (
    UIAction,
    UINode,
    UISpecError,
    build_component,
    render_ui_card,
)
from appkit_copilotkit.ui_tools import (
    GENERATIVE_UI_TOOL,
    generative_ui_instructions,
    generative_ui_toolset,
)

if TYPE_CHECKING:
    from appkit_copilotkit.components.namespace import copilotkit

__all__ = [
    "COPILOTKIT_VERSION",
    "DEFAULT_PREFIX",
    "GENERATIVE_UI_TOOL",
    "CardError",
    "CardRenderSpec",
    "FrontendToolSpec",
    "HitlOption",
    "HitlSpec",
    "ToolRenderSpec",
    "UIAction",
    "UICatalog",
    "UINode",
    "UISpecError",
    "build_component",
    "card_action",
    "card_payload",
    "copilotkit",
    "default_catalog",
    "generative_ui_instructions",
    "generative_ui_toolset",
    "is_card",
    "reject_tool_call",
    "render_ui_card",
    "resolve_tool_call",
    "tool_call_expired",
]


def __getattr__(name: str) -> object:
    # Lazy: the components register shared assets on import, which the
    # backend runtime (and anything importing only specs) does not need.
    if name == "copilotkit":
        from appkit_copilotkit.components.namespace import (  # noqa: PLC0415
            copilotkit,
        )

        return copilotkit
    msg = f"module {__name__!r} has no attribute {name!r}"
    raise AttributeError(msg)
