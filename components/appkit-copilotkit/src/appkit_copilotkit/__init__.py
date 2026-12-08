"""CopilotKit v2 React UI for Reflex, backed by a Python AG-UI runtime."""

from typing import TYPE_CHECKING

from appkit_copilotkit.bridge import (
    reject_tool_call,
    resolve_tool_call,
    tool_call_expired,
)
from appkit_copilotkit.constants import COPILOTKIT_VERSION, DEFAULT_PREFIX
from appkit_copilotkit.cards import CardError, card_payload, is_card
from appkit_copilotkit.models import (
    CardRenderSpec,
    FrontendToolSpec,
    HitlOption,
    HitlSpec,
    ToolRenderSpec,
)

if TYPE_CHECKING:
    from appkit_copilotkit.components.namespace import copilotkit

__all__ = [
    "COPILOTKIT_VERSION",
    "DEFAULT_PREFIX",
    "CardError",
    "CardRenderSpec",
    "FrontendToolSpec",
    "HitlOption",
    "HitlSpec",
    "ToolRenderSpec",
    "card_payload",
    "copilotkit",
    "is_card",
    "reject_tool_call",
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
