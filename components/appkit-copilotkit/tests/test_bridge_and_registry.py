"""Tool bridge events, specs, registry and run tracker."""

import pytest
from _copilotkit_test_support import make_agent

from appkit_copilotkit import (
    FrontendToolSpec,
    reject_tool_call,
    resolve_tool_call,
    tool_call_expired,
)
from appkit_copilotkit.backend.runtime import (
    AgentRegistration,
    AgentRegistry,
    RunTracker,
    ThreadAccessDeniedError,
)


def _js(spec: object) -> str:
    args = dict(spec.args)
    return next(str(v) for k, v in args.items() if str(k) == "function")


class TestBridge:
    def test_resolve_serializes_non_strings_as_json(self) -> None:
        js = _js(resolve_tool_call("c1", {"ok": True}))
        assert js.startswith("(window.__appkitCopilotkit.resolve(")
        assert '"c1"' in js
        assert '\\"ok\\": true' in js

    def test_resolve_keeps_strings(self) -> None:
        assert '"done"' in _js(resolve_tool_call("c1", "done"))

    def test_ids_are_escaped(self) -> None:
        js = _js(resolve_tool_call('x");alert(1);("', "v"))
        assert 'x\\");alert(1);(\\"' in js

    def test_reject(self) -> None:
        js = _js(reject_tool_call("c2", "boom"))
        assert js == '(window.__appkitCopilotkit.reject("c2", "boom"))'


class TestToolCallExpired:
    @pytest.mark.parametrize(
        ("deadline", "now", "expected"),
        [
            (None, 10_000_000, False),
            (1_000_000, 900_000, False),
            (1_000_000, 1_004_999, False),
            (1_000_000, 1_005_001, True),
        ],
    )
    def test_tolerance(
        self, deadline: float | None, now: float, *, expected: bool
    ) -> None:
        assert tool_call_expired(deadline, now_ms=now) is expected

    def test_custom_tolerance(self) -> None:
        assert tool_call_expired(1000, now_ms=1001, tolerance_ms=0) is True

    def test_uses_wall_clock(self) -> None:
        assert tool_call_expired(0) is True
        assert tool_call_expired(10**15) is False


def test_frontend_tool_spec_defaults() -> None:
    spec = FrontendToolSpec(name="t")
    assert spec.parameters == {"type": "object", "properties": {}}
    assert spec.follow_up is True


class TestRegistry:
    def test_register_and_get(self) -> None:
        reg = AgentRegistry()
        reg.register(AgentRegistration(agent_id="a", agent=make_agent()))
        assert reg.get("a") is not None
        assert reg.get("b") is None
        assert len(reg) == 1

    def test_display_name_falls_back_to_id(self) -> None:
        agent = make_agent()
        assert AgentRegistration(agent_id="a", agent=agent).name == "a"
        assert (
            AgentRegistration(agent_id="a", agent=agent, display_name="A").name == "A"
        )

    def test_replacing_keeps_one_entry(self) -> None:
        reg = AgentRegistry()
        reg.register(AgentRegistration(agent_id="a", agent=make_agent()))
        reg.register(AgentRegistration(agent_id="a", agent=make_agent()))
        assert len(reg) == 1


class TestRunTracker:
    def test_owner_is_bound_on_first_claim(self) -> None:
        tracker = RunTracker()
        tracker.claim("t", 1)
        tracker.claim("t", 1)
        with pytest.raises(ThreadAccessDeniedError):
            tracker.claim("t", 2)

    def test_start_finish(self) -> None:
        tracker = RunTracker()
        run = tracker.start("t", 1)
        assert tracker.is_running("t")
        tracker.finish("t", run)
        assert not tracker.is_running("t")
        assert run.done

    def test_finish_ignores_stale_token(self) -> None:
        tracker = RunTracker()
        old = tracker.start("t", 1)
        tracker.start("t", 1)
        tracker.finish("t", old)
        assert tracker.is_running("t")

    def test_stop(self) -> None:
        tracker = RunTracker()
        assert tracker.stop("t", 1) is False
        run = tracker.start("t", 1)
        assert tracker.stop("t", 1) is True
        assert run.token.cancelled

    def test_new_run_cancels_previous(self) -> None:
        tracker = RunTracker()
        old = tracker.start("t", 1)
        new = tracker.start("t", 1)
        assert old.token.cancelled
        assert tracker.active("t") is new

    def test_check_access_does_not_claim(self) -> None:
        tracker = RunTracker()
        tracker.check_access("t", 1)
        assert tracker.owner("t") is None
        tracker.claim("t", 1)
        with pytest.raises(ThreadAccessDeniedError):
            tracker.check_access("t", 2)

    def test_evicts_least_recently_used_idle_threads(self) -> None:
        tracker = RunTracker(max_threads=2)
        tracker.start("busy", 1)
        tracker.claim("a", 1)
        tracker.claim("b", 1)
        assert tracker.owner("busy") == 1
        assert tracker.owner("a") is None
        assert tracker.owner("b") == 1
