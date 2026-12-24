# Models and providers

A model is a row in the table `assistant_ai_models` that an administrator edits. `processor_type` names the provider: `openai`, `claude`, `gemini`, `perplexity`, `groq`, `openrouter`, `zai`, `sambanova`, `cloudflare`, `cohere`, `ollama`, or `lorem_ipsum` for a placeholder that needs no key.

A model is offered to a user when it is active, has a key (not needed for `ollama` and `lorem_ipsum`), and its role matches. `cloudflare` also needs a base URL.

## Use the models in your own agent

An agent of `appkit-copilotkit` can take its model from the same table. Return it from the agent's `prepare_run` hook:

```python
from ag_ui.core import RunAgentInput

from appkit_assistant.chat.models import available_models, default_model
from appkit_assistant.chat.providers import (
    RunFeatures,
    language_model,
    plan_provider,
)
from appkit_auth.users import User
from appkit_copilotkit.backend.runtime import RunOptions, RunRejectedError


async def prepare_run(user: User, _run_input: RunAgentInput) -> RunOptions:
    model = default_model(await available_models(user))
    if model is None:
        raise RunRejectedError("model_unavailable", "No model is set up for you.")
    plan = plan_provider(model, RunFeatures())
    return RunOptions(
        deps=None,
        model=language_model(model),
        model_settings=plan.settings,
        capabilities=plan.capabilities,
        instructions=plan.instructions,
    )
```

- `available_models(user)` checks activity, key and role. Never load the rows without it.
- `language_model` caches one client for each configuration, so call it for every run.
- `RunFeatures(web_search=True)` asks for the provider's own web search. Check the user's role first.

## Count the usage

```python
from appkit_assistant.chat.usage import RunUsageReport
from appkit_assistant.setup import create_assistant_router


async def count(report: RunUsageReport) -> None:
    await billing.add(report.user_id, report.model_id, report.usage.output_tokens)


router = create_assistant_router(usage_hook=count)
```

The hook runs after each run of a model with tracking switched on. The report has `user_id`, `thread_id`, `model_id`, `model_name`, `provider` and `usage`. `provider` ends in `_azure` for Azure deployments.

## Add a provider

This is a change to the package, not to an app.

If the provider has an OpenAI-compatible chat endpoint:

1. Add an entry to `COMPATIBLE` in `chat/providers/compatible.py`:

   ```python
   COMPATIBLE = {
       # the existing entries
       "example": CompatibleModels("https://api.example.com/v1"),
   }
   ```

2. Add the name to `PROVIDER_TYPES` in `chat/models.py`.
3. Add it to `KNOWN_PROCESSOR_TYPES` and `PROCESSOR_DEFAULT_ICONS` in `components/ai_model_dialogs.py`. Without this, administrators cannot select it.

For any other provider, write a module in `chat/providers/` with a class that has these two methods, and add an instance to `PROVIDERS` in `chat/providers/__init__.py`. Steps 2 and 3 stay the same.

```python
from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings

from appkit_assistant.chat.models import ChatModel
from appkit_assistant.chat.providers.base import ProviderPlan, RunFeatures


class ExampleModels:
    def build(self, model: ChatModel) -> Model:
        """The pydantic-ai model. The caller caches it."""
        ...

    def plan(self, model: ChatModel, features: RunFeatures) -> ProviderPlan:
        """Settings and native tools of one run."""
        return ProviderPlan(ModelSettings(temperature=model.temperature))
```

`model.api_key` is a secret. Do not log it.
