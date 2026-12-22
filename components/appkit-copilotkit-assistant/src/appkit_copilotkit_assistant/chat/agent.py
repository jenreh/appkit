"""The assistant agent and how its runs are prepared."""

import logging
from dataclasses import dataclass
from typing import Any, Final

from ag_ui.core import RunAgentInput
from pydantic_ai import Agent
from pydantic_ai.toolsets import AbstractToolset

from appkit_assistant.backend.services.system_prompt_builder import (
    get_system_prompt_builder,
)
from appkit_auth.users import User
from appkit_copilotkit.a2ui_tools import a2ui_toolset
from appkit_copilotkit.backend.runtime import AgentRegistration, RunOptions, RunOutcome
from appkit_copilotkit.sources import ShowSources
from appkit_copilotkit_assistant.chat import attachments
from appkit_copilotkit_assistant.chat.attachments import ModelAbilities, plan_files
from appkit_copilotkit_assistant.chat.mcp import (
    ServerSurfaces,
    answer_app_page,
    server_prompts,
    server_toolsets,
)
from appkit_copilotkit_assistant.chat.providers import language_model, plan_provider
from appkit_copilotkit_assistant.chat.run_plan import RunPlan, plan_run
from appkit_copilotkit_assistant.chat.threads import AssistantThreads
from appkit_copilotkit_assistant.chat.usage import RunUsageReport, UsageHook
from appkit_copilotkit_assistant.files.service import FileService

logger = logging.getLogger(__name__)

AGENT_ID: Final = "assistant"


@dataclass(frozen=True)
class RunDeps:
    """Whose run it is. Tools must not reach beyond this user and thread."""

    user_id: int
    thread_id: str


@dataclass(frozen=True)
class RunPreparer:
    """Builds the options of each run from what the user selected."""

    threads: AssistantThreads
    files: FileService
    usage_hook: UsageHook | None = None

    async def __call__(self, user: User, run_input: RunAgentInput) -> RunOptions:
        plan = await plan_run(user, run_input)
        model = language_model(plan.model)
        provider = plan_provider(plan.model, plan.features)
        files = await plan_files(
            self.files,
            user.user_id,
            run_input,
            ModelAbilities(
                model.profile,
                plan.model.supports_attachments,
                plan.model.supports_tools,
            ),
        )
        prompt = await get_system_prompt_builder().build(
            server_prompts(plan.mcp_servers)
        )

        async def finish(outcome: RunOutcome) -> None:
            await self._finish(plan, outcome)

        return RunOptions(
            deps=RunDeps(user.user_id, plan.thread_id),
            model=model,
            model_settings=provider.settings,
            toolsets=[
                *([files.toolset] if files.toolset else []),
                *await self._toolsets(plan),
            ],
            capabilities=[*provider.capabilities, files.capability],
            instructions="\n\n".join(
                part
                for part in (
                    prompt,
                    provider.instructions,
                    attachments.INSTRUCTIONS if files.capability.contents else None,
                )
                if part
            ),
            notices=files.notices,
            on_finish=finish,
        )

    @staticmethod
    async def _toolsets(plan: RunPlan) -> list[AbstractToolset[Any]]:
        if not plan.model.supports_tools:
            return []
        servers = await server_toolsets(plan.mcp_servers, plan.user.user_id)
        return [a2ui_toolset(), *servers]

    async def _finish(self, plan: RunPlan, outcome: RunOutcome) -> None:
        user_id = plan.user.user_id
        await self.threads.record_run(user_id, plan.thread_id, plan.selection)
        if self.usage_hook is None or not plan.model.enable_tracking:
            return
        model = plan.model
        await self.usage_hook(
            RunUsageReport(
                user_id=user_id,
                thread_id=plan.thread_id,
                model_id=model.model_id,
                model_name=model.name,
                provider=f"{model.provider}_azure"
                if model.on_azure
                else model.provider,
                usage=outcome.usage,
            )
        )


def assistant_agent(
    threads: AssistantThreads,
    files: FileService,
    *,
    usage_hook: UsageHook | None = None,
) -> AgentRegistration:
    """The one agent all users share; everything else is decided per run."""
    agent: Agent[RunDeps, str] = Agent(
        deps_type=RunDeps, name=AGENT_ID, capabilities=[ShowSources()]
    )
    return AgentRegistration(
        AGENT_ID,
        agent,
        a2ui=True,
        prepare_run=RunPreparer(threads, files, usage_hook),
        mcp_app_handler=answer_app_page,
        surface_action_handler=ServerSurfaces(threads),
    )
