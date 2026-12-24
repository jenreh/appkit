# Change and test the package

## Where things live

| Folder | Responsibility |
| --- | --- |
| `chat/` | Turns the selection into a checked run plan; providers, MCP, threads |
| `files/` | Upload, text extraction, storage, search |
| `backend/` | Tables, repositories and services of the admin data |
| `components/` | Admin tables and the chat component |
| `state/`, `ui/` | States, and the parts of the chat page |

`tests/test_architecture.py` enforces these rules:

- Only `chat/providers/` imports the SDK of a provider. The one exception is `backend/services/skill_service.py`.
- `files/` does not import `chat/`.
- `backend/`, `chat/` and `files/` do not import the page. They send error codes, and `texts.py` holds the German texts.

## Checks on each run

`chat/run_plan.py` turns the selection from the browser into a `RunPlan`. A forbidden or unknown model refuses the run with `model_unavailable`. Tools, servers and skills that the user may not use are dropped. A new choice needs its check there.

## Keep the page fast

- A normal Reflex event blocks all later clicks. Read and write the database in `@rx.event(background=True)`, outside of `async with self`.
- An event that opens a thread has to return `thread_opened(thread_id)` from `appkit_assistant.bridge`. The browser already shows the clicked thread and waits for this answer.

## Tests

Pass the root configuration. Otherwise pytest uses the one of the component, and async tests fail:

```bash
uv run pytest -c pyproject.toml components/appkit-assistant/tests
```

The tests of the search index need PostgreSQL with pgvector and are skipped without it. Name an empty database, because they drop and create the file tables:

```bash
export APPKIT_TEST_POSTGRES_URL='postgresql+psycopg://user:password@localhost/files_test'
```

Never call a real provider. Replace the model with a `FunctionModel`:

```python
from collections.abc import AsyncIterator

import pytest
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel

from appkit_assistant.chat import agent as agent_module


@pytest.fixture
def scripted_model(monkeypatch: pytest.MonkeyPatch) -> None:
    async def answer(
        messages: list[ModelMessage], _info: AgentInfo
    ) -> AsyncIterator[str]:
        yield f"answer {len(messages)}"

    model = FunctionModel(stream_function=answer)
    monkeypatch.setattr(agent_module, "language_model", lambda _model: model)
```

A test of `language_model` itself has to call `language_model.cache_clear()`, because clients are cached.

Admin handlers are guarded. In a unit test, patch `appkit_user.authentication.decorators._denial` with `AsyncMock(return_value=(False, None))` to let them run.
