# Test guide

## Run the tests

```bash
task test
```

This runs all tests with coverage, which has to stay at 80% or more. To run a part of them, always pass the configuration of the repository. Otherwise pytest picks the one of the component, and async tests fail:

```bash
uv run pytest -c pyproject.toml --no-cov components/appkit-assistant/tests
```

```bash
uv run pytest -c pyproject.toml --no-cov components/appkit-imagecreator/tests
```

```bash
uv run pytest -c pyproject.toml --no-cov tests/app
```

| Folder | Tests |
| --- | --- |
| `components/appkit-assistant/tests` | The assistant |
| `components/appkit-imagecreator/tests` | The image creator |
| `tests/app` | The app and the agent plugin |

`appkit-commons`, `appkit-user`, `appkit-mantine` and `appkit-copilotkit` have their tests in their own repositories.

## Tests that need PostgreSQL

The file search of the assistant uses pgvector. Its tests are skipped unless you name an empty database. They drop and create the file tables there:

```bash
export APPKIT_TEST_POSTGRES_URL='postgresql+psycopg://user:password@localhost/files_test'
```

## Shared fixtures

They come from `appkit_commons.testing`. Each `conftest.py` loads them with `pytest_plugins = ["appkit_commons.testing"]`.

| Fixture | Gives you |
| --- | --- |
| `async_engine` | An SQLite database in memory, with all tables |
| `async_session_factory` | A factory for sessions on that database |
| `async_session` | One session |
| `clean_service_registry` | An empty service registry |
| `mock_secret_provider`, `mock_secrets` | Secrets from the environment, without Azure Key Vault |
| `faker_instance` | Test data from Faker |
| `temp_dir` | A temporary folder |
| `captured_logs` | The log output |

Import `appkit_commons.testing` before the modules of a package. It registers the configuration that they read during their import.

Fixtures for one package, such as factories for its table rows, are in its own `conftest.py`.

## Rules

- Async tests need no marker, because `asyncio_mode` is `auto`.
- Never call a real provider. Replace a chat model with a `FunctionModel` of pydantic-ai, an SDK client with a mock, and HTTP requests with `httpx2.MockTransport`.
- Admin event handlers are guarded. The `caller_is_admin` fixture of both packages lets them run, and separate tests check that every handler has its guard.
- Test what the code does for its caller, not how it does it.
- Cover the failure too: missing rows, forbidden users, a provider that does not answer.

## The agent plugin

`tests/app/test_agent_plugin.py` checks that the examples in `agent-plugin/` and in the package READMEs import names that exist. If it fails after you changed a public API, update the skill and the README.
