"""The render_ui / describe_ui_components tools for pydantic-ai agents."""

import json
from typing import Any

from pydantic_ai import Agent
from pydantic_ai.messages import (
    ModelMessage,
    ModelResponse,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.function import AgentInfo, FunctionModel

from appkit_copilotkit import (
    GENERATIVE_UI_TOOL,
    generative_ui_instructions,
    generative_ui_toolset,
    is_card,
)
from appkit_copilotkit.backend.runtime.setup import configured_agent
from appkit_copilotkit.configuration import CopilotKitAgentConfig
from appkit_copilotkit.ui_tools import DESCRIBE_TOOL

GOOD = {"type": "card", "children": [{"type": "text", "children": ["Hello"]}]}
BAD = {"type": "card", "props": {"colr": "red"}}


def _scripted(*calls: tuple[str, dict[str, Any]]) -> FunctionModel:
    """Call the tools in order, then answer with text."""

    def respond(messages: list[ModelMessage], _info: AgentInfo) -> ModelResponse:
        step = sum(isinstance(m, ModelResponse) for m in messages)
        if step < len(calls):
            name, args = calls[step]
            return ModelResponse(parts=[ToolCallPart(name, json.dumps(args))])
        return ModelResponse(parts=[TextPart("done")])

    return FunctionModel(respond)


def _parts(result: Any, kind: type) -> list[Any]:
    return [p for m in result.all_messages() for p in m.parts if isinstance(p, kind)]


def _agent(model: FunctionModel) -> Agent[None, str]:
    return Agent(model, toolsets=[generative_ui_toolset()])


async def test_render_ui_returns_a_card() -> None:
    result = await _agent(
        _scripted((GENERATIVE_UI_TOOL, {"spec": GOOD, "summary": "Hi"}))
    ).run("x")
    (returned,) = _parts(result, ToolReturnPart)
    assert is_card(returned.content)
    assert returned.content["summary"] == "Hi"


async def test_bad_spec_asks_the_model_to_retry() -> None:
    model = _scripted(
        (GENERATIVE_UI_TOOL, {"spec": BAD, "summary": "x"}),
        (GENERATIVE_UI_TOOL, {"spec": GOOD, "summary": "x"}),
    )
    result = await _agent(model).run("x")
    retried, built = _parts(result, ToolReturnPart)
    assert retried.outcome == "retried"
    assert "The spec is invalid: root (card): unknown prop 'colr'" in retried.content
    assert built.outcome == "success"
    assert is_card(built.content)


async def test_describe_components() -> None:
    result = await _agent(_scripted((DESCRIBE_TOOL, {"names": ["badge", "nope"]}))).run(
        "x"
    )
    (returned,) = _parts(result, ToolReturnPart)
    assert "variant" in returned.content["badge"]["props"]
    assert "error" in returned.content["nope"]


def test_instructions_explain_spec_and_list_components() -> None:
    text = generative_ui_instructions()
    assert GENERATIVE_UI_TOOL in text
    assert DESCRIBE_TOOL in text
    assert '"kind": "submit"' in text
    assert "bar_chart" in text
    assert "map.marker" in text


async def test_toolset_brings_its_instructions() -> None:
    seen: list[str] = []

    def respond(messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        seen.append(info.instructions or "")
        seen.extend(tool.name for tool in info.function_tools)
        return ModelResponse(parts=[TextPart("ok")])

    await Agent(FunctionModel(respond), toolsets=[generative_ui_toolset()]).run("x")
    assert "Components by library" in seen[0]
    assert {GENERATIVE_UI_TOOL, DESCRIBE_TOOL} <= set(seen)


async def test_configured_agent_gets_the_tools() -> None:
    names: list[str] = []

    def respond(_messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        names.extend(tool.name for tool in info.function_tools)
        return ModelResponse(parts=[TextPart("ok")])

    config = CopilotKitAgentConfig(model="test", generative_ui=True)
    registration = configured_agent("designer", config)
    await registration.agent.run("x", model=FunctionModel(respond))
    assert GENERATIVE_UI_TOOL in names

    plain = configured_agent("plain", CopilotKitAgentConfig(model="test"))
    names.clear()
    await plain.agent.run("x", model=FunctionModel(respond))
    assert GENERATIVE_UI_TOOL not in names
