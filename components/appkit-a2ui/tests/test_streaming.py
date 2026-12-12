"""Streaming compiler: chunking invariance, valid partial snapshots, errors."""

import json

import pytest

from appkit_a2ui.constants import A2UI_VERSION
from appkit_a2ui.streaming import (
    SurfaceStream,
    compile_spec,
    normalize_spec,
    set_pointer,
)
from appkit_a2ui.validation import A2uiSpecError


def _feed_all(spec: str, step: int, mantine) -> SurfaceStream:
    stream = SurfaceStream("s1", [mantine])
    for i in range(0, len(spec), step):
        stream.feed(spec[i : i + step])
    return stream


def test_compile_spec_produces_three_ops(dashboard_spec, mantine) -> None:
    ops = compile_spec(dashboard_spec, "s1", [mantine])
    assert [next(k for k in op if k != "version") for op in ops] == [
        "createSurface",
        "updateComponents",
        "updateDataModel",
    ]
    assert all(op["version"] == A2UI_VERSION for op in ops)
    ids = [c["id"] for c in ops[1]["updateComponents"]["components"]]
    assert ids[0] == "root"
    assert len(ids) == len(set(ids)) == 7
    assert ops[2]["updateDataModel"]["value"]["sales"][0] == {
        "region": "EMEA",
        "rev": 120,
    }


@pytest.mark.parametrize("step", [1, 2, 3, 7, 50])
def test_every_chunk_size_gives_same_final_result(
    dashboard_spec, mantine, step
) -> None:
    expected = compile_spec(dashboard_spec, "s1", [mantine])
    stream = _feed_all(dashboard_spec, step, mantine)
    assert stream.close() == expected


def test_partial_snapshots_are_always_valid_shape(dashboard_spec, mantine) -> None:
    stream = SurfaceStream("s1", [mantine])
    known = set(mantine.components)
    seen = 0
    for ch in dashboard_spec:
        stream.feed(ch)
        snap = stream.snapshot()
        if not snap:
            continue
        seen += 1
        assert [next(k for k in op if k != "version") for op in snap][:2] == [
            "createSurface",
            "updateComponents",
        ]
        comps = snap[1]["updateComponents"]["components"]
        assert comps[0]["id"] == "root"
        assert len({c["id"] for c in comps}) == len(comps)
        assert {c["component"] for c in comps} <= known
        json.dumps(snap)
    assert seen > 100


def test_components_arrive_progressively(dashboard_spec, mantine) -> None:
    stream = SurfaceStream("s1", [mantine])
    counts = []
    for i in range(0, len(dashboard_spec), 4):
        stream.feed(dashboard_spec[i : i + 4])
        counts.append(stream.component_count)
    assert counts[0] == 0
    assert counts == sorted(counts)
    assert max(counts) == 7
    assert len(set(counts)) > 4


def test_snapshot_is_a_deep_copy(dashboard_spec, mantine) -> None:
    stream = _feed_all(dashboard_spec, 100, mantine)
    snap = stream.snapshot()
    snap[1]["updateComponents"]["components"].clear()
    assert stream.snapshot()[1]["updateComponents"]["components"]


def test_feed_reports_delta(mantine) -> None:
    stream = SurfaceStream("s1", [mantine])
    delta = stream.feed("root = Stack([a])\n")
    assert delta.changed
    assert delta.new_component_ids == ["root"]
    delta = stream.feed("$/x = 1\n")
    assert delta.data_changed
    assert stream.feed("").changed is False


def test_unknown_component_ends_stream_but_keeps_partial(mantine) -> None:
    stream = SurfaceStream("s1", [mantine])
    for line in ["root = Stack([a, b])\n", 'a = Title("ok")\n', "b = Nope(1)\n"]:
        stream.feed(line)
    assert stream.error
    assert stream.snapshot()  # last good state is still renderable
    assert stream.feed('c = Title("x")\n').changed is False
    with pytest.raises(A2uiSpecError):
        stream.close()


def test_dangling_reference_fails_on_close(mantine) -> None:
    stream = SurfaceStream("s1", [mantine])
    stream.feed('root = Stack([a, missing])\na = Title("x")\n')
    with pytest.raises(A2uiSpecError, match="missing"):
        stream.close()


def test_empty_spec_fails(mantine) -> None:
    with pytest.raises(A2uiSpecError, match="root"):
        compile_spec("", "s1", [mantine])


def test_normalize_strips_tags_and_fences() -> None:
    assert normalize_spec("<a2ui>\nroot = X()\n</a2ui>").strip() == "root = X()"
    assert normalize_spec("```a2ui\nroot = X()\n```").strip() == "root = X()"


def test_tagged_spec_compiles(mantine) -> None:
    ops = compile_spec('<a2ui>root = Title("hi")</a2ui>', "s1", [mantine])
    assert ops[1]["updateComponents"]["components"][0]["text"] == "hi"


def test_basic_catalog_with_button_action(basic) -> None:
    spec = (
        'root = Column([t, b])\nt = Text("Hi")\n'
        'b = Button(l, "primary", Event("go", {a: 1}))\nl = Text("Go")\n'
    )
    ops = compile_spec(spec, "s2", [basic])
    assert ops[0]["createSurface"]["catalogId"] == basic.id
    button = next(c for c in ops[1]["updateComponents"]["components"] if c["id"] == "b")
    assert button["action"]["event"]["name"] == "go"


def test_json_format_streams_and_matches(mantine) -> None:
    msgs = [
        {
            "version": "1.0",
            "createSurface": {"surfaceId": "j1", "catalogId": mantine.id},
        },
        {
            "version": "1.0",
            "updateComponents": {
                "surfaceId": "j1",
                "components": [
                    {"id": "root", "component": "Stack", "children": ["t"]},
                    {"id": "t", "component": "Title", "text": "Hello"},
                ],
            },
        },
        {
            "version": "1.0",
            "updateDataModel": {"surfaceId": "j1", "path": "/", "value": {"a": 1}},
        },
    ]
    text = json.dumps(msgs)
    stream = SurfaceStream("j1", [mantine], fmt="json")
    for i in range(0, len(text), 9):
        stream.feed(text[i : i + 9])
    ops = stream.close()
    assert ops[1]["updateComponents"]["components"][1]["text"] == "Hello"
    assert ops[2]["updateDataModel"]["value"] == {"a": 1}


def test_data_model_paths_merge(mantine) -> None:
    stream = SurfaceStream("s1", [mantine])
    stream.feed('root = Title("x")\n$/a/b = 1\n$/a/c = 2\n$/list = [1, 2]\n')
    data = stream.snapshot()[2]["updateDataModel"]["value"]
    assert data == {"a": {"b": 1, "c": 2}, "list": [1, 2]}


def test_set_pointer_variants() -> None:
    root: dict = {"a": {"b": [1, 2]}}
    set_pointer(root, "/a/b/0", 9)
    set_pointer(root, "/a/b/-", 3)
    set_pointer(root, "/a/c~1d", "x")
    set_pointer(root, "/a/b/1", None, present=False)
    set_pointer(root, "/new/deep", 1)
    set_pointer(root, "/a/c~1d", None, present=False)
    assert root == {"a": {"b": [9, 3]}, "new": {"deep": 1}}
