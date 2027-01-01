<!-- markdownlint-disable MD033 MD041 -->
<div align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="https://github.com/jenreh/appkit/blob/main/appkit_demo/assets/img/appkit_logo_dark.svg?raw=true" />
  <img src="https://github.com/jenreh/appkit/blob/main/appkit_demo/assets/img/appkit_logo.svg?raw=true" alt="AppKit logo" width="180" />
</picture>
<p>&nbsp;</p>
<p>A production-ready Reflex application framework with Mantine UI components,<br />
enterprise authentication, AI assistants, image generation, and MCP integration.</p>

<p>
<a href="https://www.python.org/"><img src="https://img.shields.io/badge/Python-3.14%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.14" /></a>
<a href="https://reflex.dev/"><img src="https://img.shields.io/badge/Reflex-0.12%2B-5646ED?style=flat-square" alt="Reflex 0.12+" /></a>
<a href="https://mantine.dev/"><img src="https://img.shields.io/badge/Mantine-9.9.0-339AF0?style=flat-square" alt="Mantine 9.9.0" /></a>
<a href="https://github.com/jenreh/appkit/releases/latest"><img src="https://img.shields.io/github/v/release/jenreh/appkit?style=flat-square&label=version&color=2F855A" alt="Latest version" /></a>
</p>

<p>
<a href="#overview">Overview</a> |
<a href="#screenshots">Screenshots</a> |
<a href="#packages">Packages</a> |
<a href="#getting-started">Getting Started</a> |
<a href="#skills-for-coding-agents">Agent Skills</a> |
<a href="#configuration">Configuration</a> |
<a href="#development">Development</a>
</p>
</div>
<!-- markdownlint-enable MD033 MD041 -->

## Overview

AppKit is a modular Python workspace for building authenticated, AI-enabled Reflex applications. The repository contains both a runnable application and reusable packages for assistants, agent chats, image generation, and shared UI helpers. The Mantine components, user management, and shared infrastructure come from their own repositories.

The current app combines:

- **Mantine UI for Reflex** with typed components, forms, tables, navigation, overlays, rich text editing, charts, and page templates.
- **Enterprise user management** with OAuth login, sessions, role-based access control, profile pages, password reset flows, and admin screens.
- **AI assistant workflows** with model management, file upload support, MCP app integration, slash-command style prompts, and configurable providers.
- **Image generation** with multiple generator backends, galleries, cleanup jobs, and admin-managed generator configuration.
- **MCP servers** now live in the separate [appkit-mcp-servers](https://github.com/jenreh/appkit-mcp-servers) project. They require a bearer token: add `{"Authorization": "Bearer <token>"}` as header in the MCP server settings of the assistant admin.
- **Production infrastructure** with SQLAlchemy 2.0, Alembic migrations, Pydantic settings, encrypted configuration values, PostgreSQL scheduling via PGQueuer, Docker support, and structured logging.

> [!NOTE]
> AppKit is both an application and a set of reusable workspace packages. You can run the full app locally or depend on individual packages such as `appkit-assistant` in another Reflex project.

## Screenshots

Small previews are shown below. See the [full-size screenshot gallery](./docs/SCREENSHOTS.md) for the complete images.

| Screenshot | Screenshot | Screenshot |
| --- | --- | --- |
| Assistant workspace | LLM model management | MCP server management |
| [![AppKit assistant thumbnail](./docs/images/thumbnails/appkit-assistant.png)](./docs/SCREENSHOTS.md#assistant-workspace) | [![AppKit LLM model management thumbnail](./docs/images/thumbnails/appkit-llm-mgmt.png)](./docs/SCREENSHOTS.md#llm-model-management) | [![AppKit MCP management thumbnail](./docs/images/thumbnails/appkit-mcp-mgmt.png)](./docs/SCREENSHOTS.md#mcp-server-management) |
| Image model management | User management modal | Image creator |
| [![AppKit image model management thumbnail](./docs/images/thumbnails/appkit-image-model-mgmt.png)](./docs/SCREENSHOTS.md#image-model-management) | [![AppKit user management modal thumbnail](./docs/images/thumbnails/appkit-user-mgmt-modal.png)](./docs/SCREENSHOTS.md#user-management-modal) | [![AppKit image creator thumbnail](./docs/images/thumbnails/appkit-imagecreator.jpeg)](./docs/SCREENSHOTS.md#image-creator) |

## Packages

| Package | Purpose |
| --- | --- |
| [`appkit-ui`](./components/appkit-ui) | Shared layout, templates, and navigation helpers for AppKit-style applications. |
| [`appkit-assistant`](./components/appkit-assistant) | AI assistant: chat page with threads, tools, MCP and file search, and the administration of models, MCP servers, skills and prompts. Coming from 1.x? See the [upgrade guide](./docs/upgrade-assistant-2.md). |
| [`appkit-copilotkit`](https://github.com/jenreh/appkit-copilotkit) (own repository) | CopilotKit chat components for Reflex and a Python runtime for pydantic-ai agents. |
| [`appkit-a2ui`](https://github.com/jenreh/appkit-copilotkit/tree/main/components/appkit-a2ui) (in the same repository) | A2UI surfaces drawn with Mantine components. |
| [`appkit-copilotkit-demo`](./components/appkit-copilotkit-demo) | Demo agents and pages for `appkit-copilotkit`, shown at `/examples/copilotkit`. Not published. |
| [`appkit-imagecreator`](./components/appkit-imagecreator) | Image generation workflows, galleries, generator registry, and generated-image cleanup. |
| [`appkit-commons`](https://github.com/jenreh/appkit-commons) (own repository) | Configuration, registry, database entities, repositories, encryption helpers, middleware, and scheduler support. |
| [`appkit-mantine`](https://github.com/jenreh/appkit-mantine) (own repository) | Mantine 9 components for Reflex with typed Python wrappers and an example gallery. |
| [`appkit-user`](https://github.com/jenreh/appkit-user) (own repository) | Authentication, sessions, RBAC, profile management, password reset, and user admin. |
| [`appkit-vault`](https://github.com/jenreh/appkit-vault) (own repository) | Local, Azure Key Vault compatible secret store for development. See [setup with AppKit](./docs/appkit-vault.md). |

## Getting Started

### Prerequisites

- Python 3.14 or newer
- [uv](https://docs.astral.sh/uv/)
- [Task](https://taskfile.dev/)
- PostgreSQL for the full application
- Docker, optional, for containerized runs

### Run Locally

```bash
git clone https://github.com/jenreh/appkit.git
cd appkit

task init
task admin:bootstrap
task run
```

There is no default account. `task admin:bootstrap` creates the first administrator from the secrets `app-admin-email` and `app-admin-password`. The password needs at least 12 characters with upper case, lower case, a digit and a special character, and has to be changed at the first login. Remove both secrets afterwards. The task does nothing if an active administrator exists.

The development app starts at `http://localhost:8080/` with the backend on `http://localhost:3030`.

If the database is already configured and dependencies are installed, the shorter loop is:

```bash
task sync
task db:upgrade
task run
```

> [!IMPORTANT]
> The full app expects database and secret-backed configuration values. For local development, review `configuration/config.yaml` and `configuration/config.local.yaml`, then provide the required secret values through your configured AppKit secret provider or environment overrides.

### Run It Together With Other Apps

The app is also a plugin for [appkit-host](https://github.com/jenreh/appkit-host), which serves several apps with one login. There it runs below `/appkit`, and a user needs the role `appkit_user` to open it. [`appkit_demo/plugin.py`](./appkit_demo/plugin.py) describes the app for the host, and [`appkit_demo/main.py`](./appkit_demo/main.py) starts it alone. Alone, it doesn't need `appkit-host`.
The host uses the packaged favicon for the app card and derives its gradient from that image.

If a proxy serves the app below a path such as `/demo`, it has to forward `/demo/api/...` without this path.

### Use `appkit-mantine` Separately

`appkit-mantine` is a package of its own on PyPI. Its [repository](https://github.com/jenreh/appkit-mantine) has the documentation and an example gallery with one page per component area.

```bash
uv add appkit-mantine
```

## Skills for Coding Agents

The folder [`agent-plugin`](./agent-plugin) has one skill for `appkit-assistant` and one for `appkit-imagecreator`. They explain to a coding agent how to set up, extend and test these packages. To install them in Claude Code:

```text
/plugin marketplace add jenreh/appkit
/plugin install appkit@appkit
```

The other packages have their skills in their own repositories: [appkit-commons](https://github.com/jenreh/appkit-commons), [appkit-user](https://github.com/jenreh/appkit-user), [appkit-mantine](https://github.com/jenreh/appkit-mantine) and [appkit-copilotkit](https://github.com/jenreh/appkit-copilotkit).

## Configuration

AppKit uses profile-based YAML configuration with environment-specific overrides:

| File | Purpose |
| --- | --- |
| [`configuration/config.yaml`](./configuration/config.yaml) | Default app, Reflex, database, authentication, assistant, image generator, and MCP settings. |
| [`configuration/config.local.yaml`](./configuration/config.local.yaml) | Local development overrides. |
| [`configuration/config.docker_test.yaml`](./configuration/config.docker_test.yaml) | Docker test profile. |
| [`configuration/config.prod.yaml`](./configuration/config.prod.yaml) | Production profile. |
| [`configuration/logging.yaml`](./configuration/logging.yaml) | Development logging configuration. |
| [`configuration/logging.prod.yaml`](./configuration/logging.prod.yaml) | Production logging configuration. |

### Passkeys

Users add a passkey on `/profile` and then sign in with it. The settings are in `app.authentication.passkeys`, see the [passkey guide](https://github.com/jenreh/appkit-user/blob/main/docs/user/passkeys.md). Locally, open the app as `http://localhost:8080`, because passkeys don't work on `127.0.0.1`. The production profile needs the secret `mn-passkey-rp-id` with the hostname of the deployment, and `mn-server-endpoint` must be an `https` address without a path. The app creates the passkey tables when it starts.

At startup, the application registers the routes of the assistant, the image API and the CopilotKit examples, the HTTPS and security header middleware, the image generator registry, and the scheduled cleanup services.

## Development

Common commands are defined in [`Taskfile.dist.yml`](./Taskfile.dist.yml):

| Command | Description |
| --- | --- |
| `task` | Show available tasks. |
| `task init` | Install Python, sync dependencies, install pre-commit hooks, and run migrations. |
| `task sync` | Install workspace dependencies with uv. |
| `task run` | Start the Reflex development app. |
| `task run:debug` | Start the app with debug logging. |
| `task run:prod` | Start the app in production mode on a single port. |
| `task admin:bootstrap` | Create the first administrator from secrets. |
| `task test` | Run pytest with coverage. |
| `task lint` | Run Ruff checks. |
| `task format` | Apply Ruff fixes and formatting. |
| `task db:revision -- "message"` | Create a manual Alembic revision. |
| `task db:upgrade` | Create or upgrade the tables of the login and the app. Run it after every update. |
| `task docker:build` | Build the Docker image locally. |
| `task docker:test` | Run and verify the local Docker image with Compose. |

> [!WARNING]
> Do not create Alembic migrations with autogeneration for this repository. Write migrations manually and verify the current migration chain before applying them.

## Project Layout

```text
appkit/
├── appkit_demo/               # The app: plugin, pages, navbar, assets, and migrations
├── components/                # uv workspace packages
├── agent-plugin/              # Skills for coding agents, published as a plugin
├── configuration/             # YAML profiles and logging config
├── alembic/                   # Migrations of databases from older versions
├── assets/                    # Static assets, icons, CSS, email templates, image styles
├── docs/                      # Upgrade guide, vault setup, and screenshots
├── tests/                     # Tests of the app and the agent plugin
├── Dockerfile                 # Production image build
├── docker-compose.yml         # Local container runtime
├── pyproject.toml             # Root package and uv workspace config
└── Taskfile.dist.yml          # Development task runner
```

## Runtime Surface

- Reflex frontend: `http://localhost:8080/`
- Backend API: `http://localhost:3030`
- Authenticated app routes include `/assistant`, `/image-gallery`, `/profile`, `/admin/users`, `/admin/assistant`, and `/admin/image-generators`

## Resources

- [Reflex documentation](https://reflex.dev/docs/)
- [Mantine documentation](https://mantine.dev/)
- [Model Context Protocol](https://modelcontextprotocol.io/)
- [SQLAlchemy documentation](https://docs.sqlalchemy.org/)
- [Alembic documentation](https://alembic.sqlalchemy.org/)
