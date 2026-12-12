"""Catalogs, validation, actions and prompts."""

import json

import pytest

from appkit_a2ui.actions import (
    A2uiAction,
    action_message_ids,
    format_action_message,
    is_action_message_name,
    parse_action,
)
from appkit_a2ui.catalogs import (
    UnknownCatalogError,
    get_catalog,
    mantine_catalog_json,
    resolve_catalogs,
)
from appkit_a2ui.constants import (
    A2UI_ACTION_MESSAGE_PREFIX,
    APPKIT_MANTINE_CATALOG_ID,
    BASIC_CATALOG_ID,
)
from appkit_a2ui.prompts import build_a2ui_prompt
from appkit_a2ui.validation import A2uiSpecError, is_safe_url, validate_messages


def _surface(
    components: list[dict], cid: str = APPKIT_MANTINE_CATALOG_ID
) -> list[dict]:
    return [
        {"version": "1.0", "createSurface": {"surfaceId": "s", "catalogId": cid}},
        {
            "version": "1.0",
            "updateComponents": {"surfaceId": "s", "components": components},
        },
    ]


# --- catalogs -----------------------------------------------------------------


def test_catalogs_resolve_and_prune() -> None:
    assert get_catalog(BASIC_CATALOG_ID).id == BASIC_CATALOG_ID
    pruned = get_catalog(APPKIT_MANTINE_CATALOG_ID, ["Stack", "Title"])
    assert set(pruned.components) == {"Stack", "Title"}
    assert [c.id for c in resolve_catalogs()] == [
        APPKIT_MANTINE_CATALOG_ID,
        BASIC_CATALOG_ID,
    ]
    with pytest.raises(UnknownCatalogError):
        get_catalog("https://example.com/other.json")


def test_mantine_catalog_json_is_a_copy_with_required_scope() -> None:
    doc = mantine_catalog_json()
    assert doc["protocolVersion"] == "1.0"
    assert doc["catalogId"] == APPKIT_MANTINE_CATALOG_ID
    for needed in (
        "Stack",
        "Table",
        "BarChart",
        "LineChart",
        "DonutChart",
        "Map",
        "Stat",
    ):
        assert needed in doc["components"]
    doc["components"].clear()
    assert mantine_catalog_json()["components"]


# --- validation ---------------------------------------------------------------


def test_valid_surface_passes(mantine) -> None:
    ops = _surface(
        [
            {"id": "root", "component": "Stack", "children": ["t"]},
            {"id": "t", "component": "Title", "text": "Hi"},
        ]
    )
    assert validate_messages(ops, [mantine]) == ops


@pytest.mark.parametrize(
    ("components", "message"),
    [
        ([{"id": "x", "component": "Title", "text": "a"}], "root"),
        ([{"id": "root", "component": "Nope"}], "Nope"),
        ([{"id": "root", "component": "Stack", "children": ["gone"]}], "gone"),
        ([{"id": "root", "component": "Title"}], "text"),
    ],
)
def test_invalid_surfaces_have_readable_errors(mantine, components, message) -> None:
    with pytest.raises(A2uiSpecError, match=message):
        validate_messages(_surface(components), [mantine])


def test_component_limit(mantine) -> None:
    comps = [
        {"id": "root", "component": "Stack", "children": [f"c{i}" for i in range(5)]}
    ]
    comps += [{"id": f"c{i}", "component": "Title", "text": "x"} for i in range(5)]
    with pytest.raises(A2uiSpecError, match="limit is 4"):
        validate_messages(_surface(comps), [mantine], max_components=4)


def test_depth_limit(mantine) -> None:
    comps = [
        {
            "id": "root" if i == 0 else f"n{i}",
            "component": "Stack",
            "children": [f"n{i + 1}"],
        }
        for i in range(6)
    ]
    comps.append({"id": "n6", "component": "Title", "text": "x"})
    with pytest.raises(A2uiSpecError, match="levels deep"):
        validate_messages(_surface(comps), [mantine], max_depth=4)


@pytest.mark.parametrize(
    ("url", "ok"),
    [
        ("https://a.test/x.png", True),
        ("http://a.test", True),
        ("data:image/png;base64,AAAA", True),
        ("/img/x.png", True),
        ("img/x.png", True),
        ("javascript:alert(1)", False),
        ("file:///etc/passwd", False),
        ("//evil.test/x", False),
        ("vbscript:x", False),
    ],
)
def test_url_policy(url: str, ok: bool) -> None:
    assert is_safe_url(url) is ok


def test_open_url_is_http_only() -> None:
    assert is_safe_url("data:text/plain,hi") is True
    assert is_safe_url("data:text/plain,hi", web_only=True) is False
    assert is_safe_url("/relative", web_only=True) is False
    assert is_safe_url("", web_only=True) is True


def test_bad_image_url_rejected(mantine) -> None:
    ops = _surface([{"id": "root", "component": "Image", "url": "javascript:alert(1)"}])
    with pytest.raises(A2uiSpecError, match="disallowed URL"):
        validate_messages(ops, [mantine])


def test_open_url_call_rejected(basic) -> None:
    btn = {
        "id": "root",
        "component": "Button",
        "child": "t",
        "action": {
            "functionCall": {"call": "openUrl", "args": {"url": "javascript:x"}}
        },
    }
    comps = [btn, {"id": "t", "component": "Text", "text": "go"}]
    bad = {"@call": "openUrl", "args": {"url": "file:///x"}}
    comps[1]["text"] = bad  # type: ignore[assignment]
    with pytest.raises(A2uiSpecError):
        validate_messages(_surface(comps, BASIC_CATALOG_ID), [basic])


def test_data_only_payload_is_accepted(mantine) -> None:
    ops = [
        {
            "version": "1.0",
            "updateDataModel": {"surfaceId": "s", "path": "/a", "value": 1},
        }
    ]
    assert validate_messages(ops, [mantine]) == ops


# --- actions ------------------------------------------------------------------

_ACTION = {
    "name": "pick",
    "surfaceId": "s1",
    "sourceComponentId": "b1",
    "timestamp": "2026-12-12T10:00:00Z",
    "context": {"id": "x"},
    "userMessage": "Picked x",
    "ignored": 1,
}


def test_action_parse_and_message() -> None:
    action = parse_action(_ACTION)
    assert action.surface_id == "s1"
    text = format_action_message(action)
    assert text.startswith(A2UI_ACTION_MESSAGE_PREFIX)
    assert json.loads(text.removeprefix(A2UI_ACTION_MESSAGE_PREFIX))["name"] == "pick"
    assert "ignored" not in text


@pytest.mark.parametrize(
    "bad",
    [
        "nope",
        {**_ACTION, "name": ""},
        {**_ACTION, "name": "x" * 200},
        {**_ACTION, "context": {"k": "v" * 20_000}},
        {k: v for k, v in _ACTION.items() if k != "surfaceId"},
    ],
)
def test_action_rejects_bad_input(bad) -> None:
    with pytest.raises(ValueError):
        parse_action(bad)


def test_action_message_ids_are_deterministic_and_hidden() -> None:
    mid, name = action_message_ids("run-1")
    assert (mid, name) == action_message_ids("run-1")
    assert action_message_ids("run-2")[0] != mid
    assert is_action_message_name(name)
    assert len(name.removeprefix("a2ui_action_context_")) == 43
    assert not is_action_message_name("alice")
    assert not is_action_message_name(None)


def test_action_model_roundtrip() -> None:
    assert A2uiAction.model_validate(_ACTION).wire()["sourceComponentId"] == "b1"


# --- prompts ------------------------------------------------------------------


def test_prompt_covers_both_catalogs_and_teaches_root_first() -> None:
    prompt = build_a2ui_prompt()
    assert "root =" in prompt
    assert APPKIT_MANTINE_CATALOG_ID in prompt
    assert BASIC_CATALOG_ID in prompt
    assert "BarChart(" in prompt
    assert "TextField(" in prompt


def test_prompt_prunes_and_is_smaller() -> None:
    full = build_a2ui_prompt([APPKIT_MANTINE_CATALOG_ID])
    small = build_a2ui_prompt(
        [APPKIT_MANTINE_CATALOG_ID],
        components={APPKIT_MANTINE_CATALOG_ID: ["Stack", "Title"]},
    )
    assert len(small) < len(full) / 2
    assert "BarChart(" not in small


def test_prompt_json_fallback_note() -> None:
    assert "JSON array" in build_a2ui_prompt([BASIC_CATALOG_ID], fmt="json")
