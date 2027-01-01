# AppKit

A Reflex app and a uv workspace of packages for it: AI assistant, image
generation and shared UI on Mantine.

- `appkit_demo/`: the app, with its pages, layouts and startup.
- `components/appkit-assistant`, `appkit-imagecreator`, `appkit-ui`: published on
  PyPI with one version.
- `components/appkit-copilotkit-demo`: demo agents, not published. Its imports go
  in one direction, see its README.
- `agent-plugin/`: the published agent plugin, not a skill of this repository.

`appkit-commons`, `appkit-user`, `appkit-mantine` and `appkit-copilotkit` (with
`appkit-a2ui`) come from PyPI. Change them in their own repositories. Their skills
are in the `agent-plugin/` folder there.

## Before you write code

- Never guess. If you are unsure about a library, API, tool or behavior, read
  the docs first (Context7 or a matching skill), because training data can be
  out of date. If you still can't confirm it, say so.
- Before you write, change or review Python, load the `python-coding` and
  `python-clean-code` skills. They hold this project's style and design rules.
- For Reflex code, also load `reflex-state-and-architecture`, and
  `reflex-testing-state` for tests of a state.
- Before you use `mn.*` components, load `appkit-mantine-reference` (from the
  plugin of the appkit-mantine repository).

## Commands

- `task test`: pytest, coverage must stay at 80% or more.
- `task lint`: ruff and ty. `task format` rewrites files, also code blocks in
  Markdown, so check `git status` afterwards.
- Tests of one package: `uv run pytest -c pyproject.toml --no-cov components/<package>/tests`.
  Without `-c`, async tests fail. See README_TEST_GUIDE.md.
- `task pyi`: regenerate the `.pyi` stubs after you change component props.
- Add dependencies with `uv add` (`--package <name>` for a workspace package), so
  uv.lock stays in step.

## Things the code doesn't tell you

- `task run` needs Postgres and a `.env` (see `.env.default`).
- Write Alembic migrations by hand: `task db:revision -- "message"`, never
  `--autogenerate`.
- No `rx.session()` in background tasks, callbacks or utilities. Use
  `get_session_manager().session()` from `appkit_commons.database.session_manager`.
- Chain background tasks with a reference to the class method:
  `yield MyState.background_task`.
- Combine conditions in `rx.cond` with `&` and `|`, not with `and` and `or`.
- Keep state vars on the main state class and split its methods by concern into
  mixins.
- `MantineProvider` is added automatically. Don't wrap pages in it.
- Log with `logger.debug` by default, `logger.info` for important events. No `print`.
- Keep files at 1000 lines or less.
- When the public API of `appkit-assistant` or `appkit-imagecreator` changes, update
  its README and its skill in `agent-plugin/`. `tests/app/test_agent_plugin.py`
  checks their imports.
- Other projects use the published packages. Grep the sibling projects before you
  remove or rename public API.
- Skills that belong to this project live in `.claude/skills/` (`.agents/skills`
  links to it).

## Security

- No credentials or default passwords in code, also not in migrations.
- Don't log secret values. Never use f-strings in logger calls.
- Put secrets into the YAML configuration as `secret:<name>`, and type them as
  `SecretStr`.
- Bind ports to 127.0.0.1 unless a deployment needs more.
- Use parameterized SQL.
- UI gates (`requires_admin(...)` in a page) hide markup, they do not authorize.
  Every handler or REST route that touches protected data checks on the server
  (`@is_authenticated`, `@requires_admin`, `RequiredSession`).
- Routes are default-deny. Add a route to `public_routes` only when it must work
  without a session. Pages that need a login use `@authenticated`.
- In workflows, pass GitHub event data to `run:` through `env:`, to prevent
  script injection.
- Pin actions by SHA, images by version and hooks by frozen SHA.

## Documentation

- In Markdown, link every embedded file (images, diagrams and other assets) with
  its full GitHub URL, never with a relative path:
  `https://github.com/jenreh/appkit/blob/main/<path>?raw=true`.
  The file then also shows outside the repository, for example on a package page.
- Draw diagrams as SVG files in `docs/` and embed them as images. Keep
  them professional, clean and high quality: a consistent grid, palette and
  font, readable labels, aligned connectors and no overlaps. Render each diagram
  and look at it before you commit it.

## Commits and releases

- Write Conventional Commits (`<type>(<scope>): <summary>`). No hook checks this
  here.
- Mark every breaking change with `!` after the type and add a
  `BREAKING CHANGE: <what breaks>` footer. Breaking means a user or client has to
  change something: a public name or signature, a setting, a default such as a
  port, or stored data that an older version wrote.
- Release only when the user asks, with `task release:build -- <major|minor|patch>`.
  Suggest the version part and let the user confirm it first, because the task
  commits, pushes and publishes a GitHub release. GitHub writes the release notes.

## Working style

- Work test-driven for every new behavior and bug fix, using the
  `test-driven-development` skill. Write the test first, run it and see it fail
  for the expected reason, then write the code that makes it pass. A test that
  never failed doesn't show that it checks anything.
- If an existing test fails, fix the code unless the test contradicts the
  intended behavior.
- Keep diffs small. Update README or docs/ when behavior changes.
- After a complex change, such as one across several modules or with new
  classes or branching, always check whether the code can be simplified, using
  the `code-simplifier` skill. Simpler code is easier to review. Run `task test`
  again afterwards.
