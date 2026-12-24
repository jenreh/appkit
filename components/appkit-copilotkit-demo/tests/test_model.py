"""The model of the example agents comes from the assistant's model table."""

from dataclasses import replace
from types import SimpleNamespace
from typing import Any

import pytest
from _model_test_support import EXAMPLE_MODEL

from appkit_assistant.chat.models import ChatModel
from appkit_auth.users import User
from appkit_copilotkit.backend.runtime import RunRejectedError, state_deps_factory
from appkit_copilotkit_demo.shared import model
from appkit_copilotkit_demo.shared.model import example_model, example_run
from appkit_copilotkit_demo.todos.agent import TodoState

USER = User(id=1, name="Alice", is_verified=True)
RUN_INPUT: Any = SimpleNamespace()


def _offer(monkeypatch: pytest.MonkeyPatch, *models: ChatModel) -> None:
    async def available(_user: User) -> list[ChatModel]:
        return list(models)

    monkeypatch.setattr(model, "available_models", available)


async def test_picks_the_example_model(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    other = replace(EXAMPLE_MODEL, model_id="gpt")
    _offer(monkeypatch, other, EXAMPLE_MODEL)
    assert await example_model(USER) == EXAMPLE_MODEL


@pytest.mark.parametrize("change", [{"model_id": "gpt"}, {"supports_tools": False}])
async def test_without_the_model_the_run_is_refused(
    monkeypatch: pytest.MonkeyPatch, change: dict[str, Any]
) -> None:
    _offer(monkeypatch, replace(EXAMPLE_MODEL, **change))
    with pytest.raises(RunRejectedError) as refused:
        await example_run()(USER, RUN_INPUT)
    assert refused.value.code == "model_unavailable"


async def test_run_gets_the_model_and_fresh_deps(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _offer(monkeypatch, EXAMPLE_MODEL)
    prepare = example_run(state_deps_factory(TodoState))
    first, second = await prepare(USER, RUN_INPUT), await prepare(USER, RUN_INPUT)
    assert first.model.model_name == EXAMPLE_MODEL.name
    assert first.model_settings is not None
    assert first.model_settings["temperature"] == EXAMPLE_MODEL.temperature
    assert first.deps.state is not second.deps.state
    assert (await example_run()(USER, RUN_INPUT)).deps is None
