"""Toolset behaviour: invalid input, data updates, deletes, configured agents."""

import json

import pytest
from _a2ui_test_support import GOOD_SPEC, render_args
from pydantic_ai import ModelRetry
from pydantic_ai.messages import (
    ModelRequest,
    ModelResponse,
    ToolCallPart,
    ToolReturnPart,
)

from appkit_a2ui.constants import APPKIT_MANTINE_CATALOG_ID
from appkit_copilotkit.a2ui_surfaces import replay_surfaces
from appkit_copilotkit.a2ui_tools import a2ui_toolset
from appkit_copilotkit.backend.runtime.setup import configured_agent
from appkit_copilotkit.configuration import CopilotKitAgentConfig


class Ctx:
    def __init__(self, tool_call_id: str = "c9", messages: list | None = None) -> None:
        self.tool_call_id = tool_call_id
        self.messages = messages or []


def _fn(name: str):
    return a2ui_toolset().tools[name].function


def _history() -> list:
    return [
        ModelResponse(
            parts=[ToolCallPart("render_a2ui", render_args(GOOD_SPEC), "c1")]
        ),
        ModelRequest(
            parts=[ToolReturnPart("render_a2ui", {"status": "rendered"}, "c1")]
        ),
    ]


def test_render_rejects_unknown_catalog_and_bad_spec() -> None:
    render = _fn("render_a2ui")
    with pytest.raises(ModelRetry, match="Unknown catalog_id"):
        render(Ctx(), "s", "https://x/other.json", GOOD_SPEC)
    with pytest.raises(ModelRetry, match="spec is invalid"):
        render(Ctx(), "s", APPKIT_MANTINE_CATALOG_ID, "root = Nope(1)")


def test_render_keeps_operations_out_of_return_value() -> None:
    result = _fn("render_a2ui")(Ctx("c5"), "s", APPKIT_MANTINE_CATALOG_ID, GOOD_SPEC)
    assert result.return_value == {"status": "rendered", "surfaceId": "s"}
    (event,) = result.metadata
    assert event.message_id == "a2ui-surface-c5"
    assert len(event.content["a2ui_operations"]) == 3


def test_update_and_delete_use_the_surface_from_history() -> None:
    ctx = Ctx(messages=_history())
    updated = _fn("update_a2ui_data")(ctx, "dash", "/note", "new")
    (event,) = updated.metadata
    assert event.message_id == "a2ui-surface-c1"
    assert event.content["a2ui_operations"][2]["updateDataModel"]["value"] == {
        "note": "new"
    }
    deleted = _fn("delete_a2ui_surface")(ctx, "dash")
    assert "deleteSurface" in deleted.metadata[0].content["a2ui_operations"][0]


def test_update_unknown_surface_retries() -> None:
    with pytest.raises(ModelRetry, match="No surface"):
        _fn("update_a2ui_data")(Ctx(), "nope", "/", 1)
    with pytest.raises(ModelRetry, match="No surface"):
        _fn("delete_a2ui_surface")(Ctx(), "nope")


def test_replay_skips_failed_and_applies_updates_and_deletes() -> None:
    msgs = [
        *_history(),
        ModelResponse(
            parts=[
                ToolCallPart(
                    "update_a2ui_data",
                    json.dumps({"surface_id": "dash", "path": "/note", "value": 2}),
                    "c2",
                )
            ]
        ),
        ModelRequest(
            parts=[ToolReturnPart("update_a2ui_data", {"status": "updated"}, "c2")]
        ),
        ModelResponse(
            parts=[
                ToolCallPart("render_a2ui", render_args("root = Nope(1)", "bad"), "c3")
            ]
        ),
        ModelRequest(parts=[ToolReturnPart("render_a2ui", "invalid", "c3")]),
    ]
    surfaces = replay_surfaces(msgs)
    assert list(surfaces) == ["dash"]
    assert surfaces["dash"].ops[2]["updateDataModel"]["value"] == {"note": 2}
    msgs += [
        ModelResponse(
            parts=[
                ToolCallPart(
                    "delete_a2ui_surface", json.dumps({"surface_id": "dash"}), "c4"
                )
            ]
        ),
        ModelRequest(
            parts=[ToolReturnPart("delete_a2ui_surface", {"status": "updated"}, "c4")]
        ),
    ]
    assert replay_surfaces(msgs) == {}


def test_configured_agent_gets_a2ui_tools_and_flags() -> None:
    reg = configured_agent(
        "designer", CopilotKitAgentConfig(model="test", a2ui=True, a2ui_format="json")
    )
    assert reg.a2ui
    assert reg.a2ui_format == "json"
    plain = configured_agent("plain", CopilotKitAgentConfig(model="test"))
    assert not plain.a2ui
