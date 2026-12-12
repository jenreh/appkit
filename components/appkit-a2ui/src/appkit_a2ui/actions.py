"""Renderer -> agent envelopes (``action`` / ``error``) with strict limits."""

import base64
import hashlib
import json
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from appkit_a2ui.constants import (
    A2UI_ACTION_ID_PREFIX,
    A2UI_ACTION_MESSAGE_PREFIX,
    A2UI_ACTION_NAME_PREFIX,
)

MAX_CONTEXT_BYTES = 16_000


class A2uiAction(BaseModel):
    """An ``action`` message from the renderer."""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=128)
    surface_id: str = Field(alias="surfaceId", min_length=1, max_length=128)
    source_component_id: str = Field(
        alias="sourceComponentId", min_length=1, max_length=128
    )
    timestamp: str = Field(default="", max_length=64)
    context: dict[str, Any] = Field(default_factory=dict)
    user_message: str | None = Field(default=None, alias="userMessage", max_length=2000)

    @field_validator("context")
    @classmethod
    def _limit_context(cls, value: dict[str, Any]) -> dict[str, Any]:
        if len(json.dumps(value, default=str)) > MAX_CONTEXT_BYTES:
            msg = f"action context exceeds {MAX_CONTEXT_BYTES} bytes"
            raise ValueError(msg)
        return value

    def wire(self) -> dict[str, Any]:
        """The camelCase dict as the renderer sent it."""
        return self.model_dump(by_alias=True, exclude_none=True)


class A2uiRendererError(BaseModel):
    """An ``error`` message from the renderer."""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    code: str = Field(min_length=1, max_length=64)
    message: str = Field(max_length=2000)
    surface_id: str | None = Field(default=None, alias="surfaceId", max_length=128)
    function_call_id: str | None = Field(
        default=None, alias="functionCallId", max_length=128
    )


def parse_action(raw: object) -> A2uiAction:
    """Validate a raw ``userAction`` payload; raises ``ValueError`` when invalid."""
    if not isinstance(raw, dict):
        msg = "a2ui action must be an object"
        raise ValueError(msg)
    return A2uiAction.model_validate(raw)


def format_action_message(action: A2uiAction) -> str:
    """The text of the hidden user message that carries an action to the agent."""
    return A2UI_ACTION_MESSAGE_PREFIX + json.dumps(action.wire(), sort_keys=True)


def action_message_ids(run_id: str) -> tuple[str, str]:
    """Deterministic ``(message_id, name)`` for a run, matching CopilotKit's TS."""
    digest = hashlib.sha256(run_id.encode()).digest()
    name = A2UI_ACTION_NAME_PREFIX + base64.urlsafe_b64encode(digest).rstrip(
        b"="
    ).decode("ascii")
    return A2UI_ACTION_ID_PREFIX + digest.hex(), name


def is_action_message_name(name: str | None) -> bool:
    """True for the hidden action messages (hidden from snapshots and replay)."""
    return bool(name) and str(name).startswith(A2UI_ACTION_NAME_PREFIX)
