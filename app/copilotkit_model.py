"""The model behind the CopilotKit example agents.

It comes from the model table of the assistant, so the admin page decides
about its key, role and whether it is active.
"""

import logging
from typing import Any, Final

from ag_ui.core import RunAgentInput

from appkit_auth.users import User
from appkit_copilotkit.backend.runtime import RunOptions, RunRejectedError
from appkit_copilotkit.backend.runtime.options import PrepareRun
from appkit_copilotkit.backend.runtime.registry import DepsFactory
from appkit_copilotkit_assistant.chat.models import ChatModel, available_models
from appkit_copilotkit_assistant.chat.providers import (
    RunFeatures,
    language_model,
    plan_provider,
)

logger = logging.getLogger(__name__)

MODEL_ID: Final = "openrouter-free"
"""``model_id`` in the model table: OpenRouter picks a free model per request."""
MODEL_MISSING: Final = (
    f"The examples need the model '{MODEL_ID}', active, with tool support and an "
    "API key, and your account must be allowed to use it. An administrator can "
    "set it up."
)


async def example_model(user: User) -> ChatModel:
    """The model of the examples, if ``user`` may use it.

    Raises:
        RunRejectedError: If not.
    """
    for model in await available_models(user):
        if model.model_id == MODEL_ID and model.supports_tools:
            return model
    raise RunRejectedError("model_unavailable", MODEL_MISSING)


def example_run(deps_factory: DepsFactory | None = None) -> PrepareRun:
    """``prepare_run`` of an example agent: the model and fresh deps per run."""

    async def prepare(user: User, _run_input: RunAgentInput) -> RunOptions:
        chosen = await example_model(user)
        plan = plan_provider(chosen, RunFeatures())
        deps: Any = deps_factory(user) if deps_factory is not None else None
        logger.debug("Example run uses model %s", chosen.model_id)
        return RunOptions(
            deps=deps,
            model=language_model(chosen),
            model_settings=plan.settings,
            capabilities=plan.capabilities,
            instructions=plan.instructions,
        )

    return prepare
