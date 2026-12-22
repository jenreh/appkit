"""What the user picked in the composer. It comes from the browser: untrusted."""

from typing import Any, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from appkit_copilotkit_assistant.runtime import RunRejectedError

SELECTION_PROP = "selection"
MAX_SELECTED = 50


class RunSelection(BaseModel):
    model_config = ConfigDict(frozen=True, extra="ignore")

    model_id: str = Field(min_length=1, max_length=100)
    mcp_server_ids: tuple[int, ...] = Field(default=(), max_length=MAX_SELECTED)
    skill_ids: tuple[int, ...] = Field(default=(), max_length=MAX_SELECTED)
    web_search: bool = False

    @classmethod
    def from_props(cls, forwarded_props: Any) -> Self:
        """The selection of a run request.

        Raises:
            RunRejectedError: If there is no valid selection.
        """
        props = forwarded_props if isinstance(forwarded_props, dict) else {}
        try:
            return cls.model_validate(props.get(SELECTION_PROP))
        except ValidationError as exc:
            raise RunRejectedError(
                "invalid_selection", "The model selection is invalid"
            ) from exc
