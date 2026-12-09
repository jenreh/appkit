"""ActiveRun fan-out, keep-alive frames, configuration and registry wiring."""

import asyncio
from collections.abc import AsyncIterator, Iterator

import pytest
from pydantic import SecretStr
from pydantic_ai.models.test import TestModel

from appkit_commons.registry import service_registry
from appkit_copilotkit.backend.runtime import (
    KEEP_ALIVE_FRAME,
    ActiveRun,
    AgentRegistry,
    agent_registry,
    configured_agent,
    create_copilotkit_router,
    register_configured_agents,
)
from appkit_copilotkit.configuration import (
    CopilotKitAgentConfig,
    CopilotKitConfig,
    build_model,
    copilotkit_config,
)


async def _collect(stream: AsyncIterator[str], limit: int = 10) -> list[str]:
    frames: list[str] = []
    async for frame in stream:
        frames.append(frame)
        if len(frames) >= limit:
            break
    return frames


class TestActiveRun:
    async def test_live_subscriber_gets_frames_until_close(self) -> None:
        run = ActiveRun()
        stream = run.stream(replay=False)
        task = asyncio.create_task(_collect(stream))
        await asyncio.sleep(0)
        run.publish("a")
        run.publish("b")
        run.close()
        assert await task == ["a", "b"]

    async def test_late_subscriber_replays_backlog(self) -> None:
        run = ActiveRun()
        run.publish("a")
        task = asyncio.create_task(_collect(run.stream(replay=True)))
        await asyncio.sleep(0)
        run.publish("b")
        run.close()
        assert await task == ["a", "b"]

    async def test_subscriber_after_close_gets_backlog_only(self) -> None:
        run = ActiveRun()
        run.publish("a")
        run.close()
        assert await _collect(run.stream(replay=True)) == ["a"]

    async def test_keep_alive_while_idle(self) -> None:
        run = ActiveRun()
        frames = await _collect(run.stream(replay=False, keep_alive_s=0.01), limit=2)
        assert frames == [KEEP_ALIVE_FRAME, KEEP_ALIVE_FRAME]

    async def test_overflow_disables_replay_but_not_live_frames(self) -> None:
        run = ActiveRun(max_frames=1)
        task = asyncio.create_task(_collect(run.stream(replay=False)))
        await asyncio.sleep(0)
        run.publish("a")
        run.publish("b")
        run.close()
        assert await task == ["a", "b"]
        assert run.replayable is False

    async def test_unsubscribes_on_close(self) -> None:
        run = ActiveRun()
        run.close()
        await _collect(run.stream(replay=False))
        assert not run._subscribers


@pytest.fixture
def clean_registry() -> Iterator[None]:
    registry = service_registry()
    saved = registry.snapshot()
    for cls in (CopilotKitConfig, AgentRegistry):
        if registry.has(cls):
            registry.unregister(cls)
    yield
    registry.restore(saved)


@pytest.mark.usefixtures("clean_registry")
class TestConfiguration:
    def test_defaults_without_registered_config(self) -> None:
        config = copilotkit_config()
        assert config.prefix == "/api/copilotkit"
        assert config.tool_timeout_s == 60
        assert config.agents == {}

    def test_registered_config_wins(self) -> None:
        service_registry().register(CopilotKitConfig(prefix="/api/ck"))
        assert copilotkit_config().prefix == "/api/ck"

    def test_router_uses_config_prefix(self) -> None:
        service_registry().register(CopilotKitConfig(prefix="/api/ck"))
        router = create_copilotkit_router()
        assert router.prefix == "/api/ck"
        assert agent_registry() is agent_registry()

    def test_build_model_passes_api_key(self) -> None:
        model = build_model(
            CopilotKitAgentConfig(model="openai:gpt-5-mini", api_key=SecretStr("k"))
        )
        assert model.model_name == "gpt-5-mini"

    def test_build_model_without_key_uses_inference(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            "appkit_copilotkit.configuration.infer_model", lambda _name: TestModel()
        )
        model = build_model(CopilotKitAgentConfig(model="test"))
        assert isinstance(model, TestModel)

    def test_register_configured_agents(self) -> None:
        registry = AgentRegistry()
        config = CopilotKitConfig(
            agents={
                "helper": CopilotKitAgentConfig(
                    model="test",
                    instructions="Be brief.",
                    description="Helper",
                    display_name="Helper Bot",
                ),
                "keyed": CopilotKitAgentConfig(
                    model="openai:gpt-5-mini", api_key=SecretStr("k")
                ),
            }
        )
        assert register_configured_agents(registry, config) == 2
        helper = registry.get("helper")
        assert helper is not None
        assert helper.name == "Helper Bot"
        assert helper.description == "Helper"

    def test_configured_agent_without_key_defers_model(self) -> None:
        registration = configured_agent(
            "x", CopilotKitAgentConfig(model="openai:gpt-5-mini")
        )
        assert registration.agent_id == "x"

    def test_register_nothing(self) -> None:
        assert register_configured_agents(AgentRegistry(), CopilotKitConfig()) == 0
