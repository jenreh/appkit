"""A2uiStreamTransformer and PartialArgs on recorded event sequences."""

import json

import pytest
from _a2ui_test_support import BAD_SPEC, GOOD_SPEC, render_args
from ag_ui.core import (
    ActivitySnapshotEvent,
    RunErrorEvent,
    RunFinishedEvent,
    ToolCallArgsEvent,
    ToolCallResultEvent,
    ToolCallStartEvent,
)

from appkit_copilotkit.backend.runtime.a2ui_stream import (
    A2uiStreamTransformer,
    PartialArgs,
)


def _events(call_id: str, args: str, step: int = 5) -> list:
    events: list = [
        ToolCallStartEvent(tool_call_id=call_id, tool_call_name="render_a2ui")
    ]
    events += [
        ToolCallArgsEvent(tool_call_id=call_id, delta=args[i : i + step])
        for i in range(0, len(args), step)
    ]
    return events


def _run(events: list, **kwargs) -> list:
    t = A2uiStreamTransformer(min_interval_s=0, **kwargs)
    extras = []
    for event in events:
        extras.extend(t.process(event))
    return extras


def _ops(event: ActivitySnapshotEvent) -> list:
    return event.content.get("a2ui_operations", [])


@pytest.mark.parametrize("step", [1, 3, 11, 500])
def test_partial_args_decode_any_chunking(step: int) -> None:
    spec = 'root = Title("héllo \\"q\\" \n 😀 \\ end")\n'
    args = render_args(spec)
    parts = PartialArgs()
    out = "".join(parts.feed(args[i : i + step]) for i in range(0, len(args), step))
    assert out == spec
    assert parts.spec_done
    assert parts.surface_id == "dash"
    assert parts.catalog_id.endswith("catalog.json")


def test_partial_args_wait_for_incomplete_escape() -> None:
    parts = PartialArgs()
    assert parts.feed('{"spec": "a\\') == "a"
    assert parts.feed("nb") == "\nb"
    assert not parts.spec_done


def test_building_progressive_then_final_shape() -> None:
    extras = _run(_events("c1", render_args(GOOD_SPEC)))
    assert all(isinstance(e, ActivitySnapshotEvent) for e in extras)
    assert {e.message_id for e in extras} == {"a2ui-surface-c1"}
    assert all(e.activity_type == "a2ui-surface" and e.replace for e in extras)
    assert extras[0].content == {"status": "building"}
    counts = [
        len(_ops(e)[1]["updateComponents"]["components"]) for e in extras[1:] if _ops(e)
    ]
    assert counts == sorted(counts)
    assert counts[0] < counts[-1] == 5
    assert len(set(counts)) >= 4  # visibly progressive
    last = _ops(extras[-1])
    assert [next(k for k in op if k != "version") for op in last] == [
        "createSurface",
        "updateComponents",
        "updateDataModel",
    ]
    assert last[2]["updateDataModel"]["value"] == {"note": "hello"}


def test_throttle_limits_snapshots_but_flushes_last() -> None:
    now = [0.0]
    t = A2uiStreamTransformer(min_interval_s=1.0, clock=lambda: now[0])
    extras = []
    for event in _events("c1", render_args(GOOD_SPEC)):
        extras.extend(t.process(event))
        now[0] += 0.01
    snaps = [e for e in extras if _ops(e)]
    assert len(snaps) == 1  # only the forced flush when the spec string closed
    assert len(_ops(snaps[0])[1]["updateComponents"]["components"]) == 5


def test_retry_then_success_blanks_failed_card() -> None:
    t = A2uiStreamTransformer(min_interval_s=0)
    extras = []
    for event in _events("c1", render_args(BAD_SPEC)):
        extras.extend(t.process(event))
    extras.extend(
        t.process(
            ToolCallResultEvent(
                message_id="m", tool_call_id="c1", content="The spec is invalid"
            )
        )
    )
    assert extras[-1].content == {"status": "retrying", "attempt": 2, "maxAttempts": 3}
    more = []
    for event in _events("c2", render_args(GOOD_SPEC)):
        more.extend(t.process(event))
    blanked = [e for e in more if e.message_id == "a2ui-surface-c1"]
    assert blanked[0].content == {"a2ui_operations": []}
    assert more[0].message_id == "a2ui-surface-c2"
    assert more[0].content == {"status": "building"}
    done = t.process(
        ToolCallResultEvent(
            message_id="m", tool_call_id="c2", content='{"status": "rendered"}'
        )
    )
    assert done == []
    assert t.process(RunFinishedEvent(thread_id="t", run_id="r")) == []


def test_unfinished_calls_fail_at_run_end() -> None:
    t = A2uiStreamTransformer(min_interval_s=0)
    for event in _events("c1", render_args(BAD_SPEC)):
        t.process(event)
    t.process(ToolCallResultEvent(message_id="m", tool_call_id="c1", content="retry"))
    failed = t.process(RunErrorEvent(message="boom"))
    assert failed[0].content["status"] == "failed"
    assert failed[0].message_id == "a2ui-surface-c1"


def test_other_tools_are_ignored() -> None:
    t = A2uiStreamTransformer()
    assert t.process(ToolCallStartEvent(tool_call_id="x", tool_call_name="other")) == []
    assert t.process(ToolCallArgsEvent(tool_call_id="x", delta="{}")) == []


def test_json_format_streams() -> None:
    from appkit_a2ui.constants import APPKIT_MANTINE_CATALOG_ID as CID

    msgs = [
        {"version": "1.0", "createSurface": {"surfaceId": "dash", "catalogId": CID}},
        {
            "version": "1.0",
            "updateComponents": {
                "surfaceId": "dash",
                "components": [{"id": "root", "component": "Title", "text": "Hi"}],
            },
        },
    ]
    extras = _run(_events("c1", render_args(json.dumps(msgs)), step=9))
    assert any(_ops(e) for e in extras)


def test_unknown_catalog_stops_streaming() -> None:
    args = json.dumps(
        {"surface_id": "s", "catalog_id": "https://x/y.json", "spec": GOOD_SPEC}
    )
    extras = _run(_events("c1", args))
    assert [e.content for e in extras] == [{"status": "building"}]


async def test_wrap_puts_terminal_extras_before_event() -> None:
    async def source():
        for event in _events("c1", render_args(BAD_SPEC)):
            yield event
        yield RunFinishedEvent(thread_id="t", run_id="r")

    out = [e async for e in A2uiStreamTransformer(min_interval_s=0).wrap(source())]
    assert isinstance(out[-1], RunFinishedEvent)
    assert out[-2].content["status"] == "failed"
