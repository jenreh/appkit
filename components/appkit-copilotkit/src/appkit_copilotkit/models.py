"""Serializable specs passed from Python to the CopilotKit wrapper."""

from typing import Any, Literal

from pydantic import BaseModel, Field


def _empty_object_schema() -> dict[str, Any]:
    return {"type": "object", "properties": {}}


ToolCallStatus = Literal["inProgress", "executing", "complete"]


class FrontendToolSpec(BaseModel):
    """A browser-side tool whose handler is a Reflex event.

    ``parameters`` is a JSON Schema object. It is sent to the agent unchanged
    as ``RunAgentInput.tools[].parameters``.
    """

    name: str
    description: str = ""
    parameters: dict[str, Any] = Field(default_factory=_empty_object_schema)
    follow_up: bool = True
    """Whether the agent runs again after the tool returns."""


class ToolRenderSpec(BaseModel):
    """In-chat card for calls of one tool (``useRenderTool``).

    Works for backend tools and frontend tools alike; ``name="*"`` matches
    every tool without a renderer of its own.
    """

    name: str
    title: str | None = None
    """Card title; defaults to the tool name."""
    arg_fields: list[str] | None = None
    """Arguments to show, in order; ``None`` shows all of them."""
    show_result: bool = True
    status_labels: dict[ToolCallStatus, str] = Field(default_factory=dict)
    """Overrides for the status badge (``inProgress``, ``executing``, ``complete``)."""


class HitlOption(BaseModel):
    """One button of a human-in-the-loop card; ``value`` becomes the tool result."""

    label: str
    value: Any
    color: str = "blue"
    variant: str = "filled"


def _default_options() -> list[HitlOption]:
    return [
        HitlOption(label="Approve", value="approved", color="green"),
        HitlOption(label="Reject", value="rejected", color="red", variant="light"),
    ]


class HitlSpec(BaseModel):
    """A tool the agent calls to ask the user (``useHumanInTheLoop``).

    The card shows the arguments and one button per option. The chosen
    option's ``value`` (JSON for non-strings) is returned to the agent.
    """

    name: str
    description: str = ""
    parameters: dict[str, Any] = Field(default_factory=_empty_object_schema)
    title: str | None = None
    message_field: str | None = None
    """Argument shown as the card's question text."""
    arg_fields: list[str] | None = None
    """Further arguments to show; ``None`` shows all but ``message_field``."""
    options: list[HitlOption] = Field(default_factory=_default_options, min_length=1)
    status_labels: dict[ToolCallStatus, str] = Field(default_factory=dict)
    follow_up: bool = True


class CardRenderSpec(BaseModel):
    """Chat card for calls of one tool that return a ``card_payload``.

    The card draws the tool result when it is a card, else the tool
    arguments. A string result (an error message) is shown as text.
    """

    name: str
    title: str | None = None
    """Title of the fallback text card; defaults to the tool name."""
    status_labels: dict[ToolCallStatus, str] = Field(default_factory=dict)
