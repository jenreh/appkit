"""Thread ids and the texts of failed runs."""

import pytest

from appkit_copilotkit_demo.shared.run_status import run_error_text
from appkit_copilotkit_demo.shared.threads import DemoThreadState, thread_id


@pytest.mark.parametrize(
    ("code", "text"),
    [
        ("model_rate_limited", "The limit of requests"),
        ("model_overloaded", "The model is overloaded"),
        ("run_failed", "The run failed."),
    ],
)
def test_run_error_text(code: str, text: str) -> None:
    info = {"code": code, "message": "The run failed."}
    assert run_error_text(info).startswith(text)
    assert run_error_text({"message": "boom"}) == "boom"


class _ThreadStub:
    session_key = ""


def test_thread_state_keeps_and_renews_its_key() -> None:
    state = _ThreadStub()
    ensure = DemoThreadState.__dict__["ensure_session_key"].fn
    renew = DemoThreadState.__dict__["new_conversation"].fn
    ensure(state)
    first = state.session_key
    assert len(first) == 32
    assert state.is_new
    ensure(state)
    assert state.session_key == first
    assert not state.is_new
    renew(state)
    assert state.session_key not in {"", first}
    assert state.is_new


def test_thread_id_names_the_agent() -> None:
    assert thread_id("sales").startswith("sales-")
