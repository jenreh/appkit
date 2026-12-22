"""Texts of failed runs on the example pages."""

import pytest

from app.pages.examples.copilotkit_threads import run_error_text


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
