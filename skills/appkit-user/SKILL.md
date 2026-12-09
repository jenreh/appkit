---
name: appkit-user
description: >
  appkit-user usage patterns: wiring the session guard (install_session_filter,
  add_session_guard, require_session), AuthenticationConfiguration (OAuth providers,
  public_routes, session cookie), the authenticated_page decorator, login,
  password-reset and welcome page factories, admin approval of new OAuth users,
  auth decorators and role gates, database table setup (appkit-user init-db,
  create_user_tables in Alembic), the first administrator, and shared-origin
  path prefix handling (session cookie name, app_storage_key for browser storage,
  OAuth redirect URLs). Apply automatically when setting up a new app's auth
  tables or Alembic migration, or when adding login, OAuth providers,
  protected pages or REST routes, rx.LocalStorage fields, or serving an app below a
  frontend_path.
metadata:
  author: jens-rehpoehler
  version: "1.3"
  license: MIT
---

# appkit-user Best Practices

Authentication, sessions and user management for appkit apps. For the general
path prefix helpers (`public_path`, `public_url`, `strip_public_prefix`) see the
**appkit-commons** skill.

---

## 1. Wiring

One import wires the whole guard: HTTP page loads and REST routes via the ASGI
middleware, WebSocket events via the Reflex middleware.

```python
from appkit_user.authentication import add_session_guard, install_session_filter
from appkit_user.authentication.pages import (  # noqa: F401  registers routes
    azure_oauth_callback_page,
    github_oauth_callback_page,
)
from appkit_user.user_management.pages import (
    create_login_page,
    create_password_reset_confirm_page,
    create_password_reset_request_page,
    create_welcome_page,
)

from app.components.templates import default_layout  # layouts live in the app
from app.components.welcome import app_welcome  # optional own content

create_login_page(default_layout)  # logo paths are app relative; prefixed internally
create_password_reset_request_page(default_layout)
create_password_reset_confirm_page(default_layout)
create_welcome_page(default_layout, content=app_welcome)  # required unless approval off

app = rx.App(api_transformer=[api_app, add_session_guard, add_https_middleware])
install_session_filter(app)
```

REST routes on the FastAPI app take the user from the session cookie:

```python
from appkit_user.authentication import RequiredSession  # Depends(require_session)


@router.get("/api/things")
async def list_things(user: RequiredSession) -> list[Thing]: ...
```

---

## 2. Configuration

```yaml
app:
  authentication:
    server_url: http://localhost
    server_port: 8080            # 0 or the scheme default is dropped
    session_timeout: 25          # minutes
    session_cookie_secure: true  # false only for non-TLS hosts other than localhost
    require_admin_approval: true # new OAuth users start without access (see §3)
    welcome_route: /welcome      # where pending users are fenced to
    user_admin_route: /admin/users  # link in the admin notification email
    # session_cookie_name: ""    # "" = derived from frontend_path (see §5)
    # storage_key_prefix: ""     # "" = derived from frontend_path (see §5)
    public_routes:               # fnmatch globs, app relative; all else default-deny
      - /login
      - /password-reset
      - /password-reset/confirm
      - /oauth/*/callback
    protected_routes: []         # globs guarded even if a public_routes glob matches
    session_filter_state: true   # gate WS events by handler, not route (see §4)
    public_states: []            # dotted class paths of states public pages use
    oauth_providers:
      - provider: github
        client_id: secret:my-github-client-id
        client_secret: secret:my-github-client-secret
        # redirect_url: leave unset (see §6)
    password_reset:
      token_expiry_minutes: 10
      max_requests_per_hour: 3
    login_rate_limit:            # failed password logins, stored in auth_login_throttle
      enabled: true
      max_attempts: 5            # per normalized email within window_minutes
      max_attempts_per_client: 20  # per client IP (offices share one address)
      window_minutes: 15
      lockout_minutes: 15
```

`public_routes` are matched against the route **without** the path prefix.
Never write `/knai/login` there.

Behind a reverse proxy, Reflex (>= 0.10.1) ignores `X-Forwarded-For` unless
`trusted_proxy_hops` is set in the Reflex config, so `router.session.client_ip`
is the proxy address by default. Set it to the number of trusted proxies before
using the client IP for logging or rate limits. `router.headers.cookie` keeps
every repeated cookie header; parse it with `unquote` like the session cookie.

### Login throttle and forced reset

`LoginState.process_login` consults `get_login_throttle()`
(`appkit_user.authentication.login_throttle`) before checking the password.
A locked email or client is refused with a toast and no password check runs.
Only `invalid_credentials` counts as a failure; success clears the email's
counter. Counters are rows in `auth_login_throttle` (SHA-256 keys, fixed window;
create the table with `init-db` or an Alembic migration), so
workers and restarts share them. The client key uses `router.session.client_ip`,
so set `reflex.trusted_proxy_hops` behind a proxy or all users share the
proxy's bucket. `SessionCleanupService` prunes stale rows.

If the password is correct but `needs_password_reset` is set, no session is
created. The login issues an `ADMIN_FORCED` reset token
(`password_reset_token_repo.create_token`) and redirects to
`/password-reset/confirm?token=...`.

### Database tables, first administrator and encryption key

Never write table definitions, seed scripts or key generators in the app. Run in
the project folder, next to `.env` and `configuration/`:

```bash
uv run appkit-user init-db-key       # mn-db-encryption-key -> .env, keeps existing
uv run appkit-user init-db           # creates missing auth_* tables; safe to repeat
uv run appkit-user bootstrap-admin   # after the tables exist; safe to repeat
```

**App with Alembic:** add one revision instead of running `init-db`. Importing the
helpers needs no registered configuration or encryption key.

```python
from alembic import op
from appkit_user.authentication.backend.database import (
    create_user_tables,
    drop_user_tables,
)


def upgrade() -> None:
    create_user_tables(op.get_bind())


def downgrade() -> None:
    drop_user_tables(op.get_bind())  # deletes all users and their data
```

**App without Alembic:** `await init_user_database()` (same import path) after the
service registry is configured.

Rules:

- Existing tables are skipped, never altered. Upgrades still need a migration.
- The tables follow the installed appkit-user version, not the revision date. A
  later migration that adds an appkit-user column must check that it is missing.
- `alembic upgrade --sql` works; it writes all tables because it cannot check.
- `drop_user_tables` also drops tables that existed before the revision, and fails
  while app tables still reference `auth_users`.
- Use one method per database. If the app's migrations already create `auth_*`
  tables, running `init-db` first makes them fail.

`bootstrap-admin` reads `mn-admin-email` and `mn-admin-password` and creates an
admin only while no active one exists. The password needs 12 characters with upper
case, lower case, a digit and a special character, and is changed at first login.
In code:
`appkit_user.authentication.backend.services.admin_bootstrap.bootstrap_admin()`.

---

## 3. Pages

### `@authenticated_page`

Use it for every page that needs a login. It registers the route, wraps the page
in `mn.theme_wrapper`, adds the session monitor (timeout detection) and the
`admin_only` gate, and appends the `LoadingState` reset to `on_load`
(`mn.with_loading_reset`). Do not stack it on `@rx.page`.

**Always pass `template`.** The app owns its layouts, usually in
`app/components/templates.py` (or a shared package of the project). A template
receives the rendered page content and returns it inside the app shell:

```python
# app/components/templates.py
import appkit_mantine as mn
import reflex as rx

from app.components.navbar import app_navbar


def app_template(content: rx.Component) -> rx.Component:
    """Layout of the signed-in pages: navbar left, content right."""
    return mn.app_shell(
        mn.app_shell.navbar(app_navbar()),
        mn.app_shell.main(content),
        navbar={"width": 220, "breakpoint": "sm"},
    )
```

A page passes it, together with its data loading:

```python
# app/pages/users.py
import appkit_mantine as mn
import reflex as rx
from appkit_user.authentication.components.components import requires_admin
from appkit_user.authentication.templates import authenticated_page
from appkit_user.user_management.components.user import (
    add_user_button,
    add_user_modal,
    edit_user_modal,
    search_user_input,
    user_table_view,
)
from appkit_user.user_management.states.user_states import UserState

from app.components.templates import app_template
from app.roles import ALL_ROLES


@authenticated_page(
    route="/admin/users",
    title="User administration",
    template=app_template,
    admin_only=True,
    on_load=[UserState.set_available_roles(ALL_ROLES), UserState.load_users],
)
def users_page() -> rx.Component:
    return requires_admin(
        add_user_modal(),
        edit_user_modal(),
        mn.stack(
            mn.title("User administration", order=2),
            mn.group(add_user_button(), search_user_input()),
            user_table_view(additional_components=[]),
            p="xl",
        ),
    )
```

Content from a reusable package stays free of layout and routes. The app
registers it and supplies the template:

```python
# app/pages/reports.py
from appkit_user.authentication.templates import authenticated_page
from my_feature.pages import reports_content
from my_feature.states import ReportsState

from app.components.templates import app_template

reports_page = authenticated_page(
    route="/reports",
    title="Reports",
    template=app_template,
    on_load=ReportsState.load,
)(reports_content)
```

| Argument | Default | Meaning |
| --- | --- | --- |
| `route` | `None` | App relative URL, without `frontend_path`. Always pass it |
| `title` | `None` | Browser tab title |
| `description` | `None` | Meta description |
| `template` | bare `mn.app_shell` | `(content) -> rx.Component` layout. Always pass it |
| `admin_only` | `False` | Non-admins see `default_fallback()` inside the template |
| `meta` | `None` | Extra meta tags, added to `default_meta` (viewport) |
| `script_tags` | `None` | Script components for the page |
| `on_load` | `None` | One handler or a list, run in order |

- Pass `route` explicitly: without it the URL comes from the decorator's inner
  function name, not from your page function.
- A page is registered only when its module is imported. Import it in `app.py`
  (`from app.pages.users import users_page  # noqa: F401`).
- `SessionFilter` gates the route before any `on_load` handler runs; an
  unauthenticated visitor never reaches the page handlers. A route listed in
  `public_routes` is not gated, so do not list a protected page there. The page
  decorator does not guard anything itself: to protect one page under a public
  glob such as `/examples/*`, add its route to `protected_routes`.
- With `session_filter_state: true` (the default), a public route only lets
  the page load. The page's own handlers need `@public_event` or
  `@public_state`, or their state in `public_states` (see §4).
- `admin_only` only switches the rendered content. `on_load` still runs for
  non-admins, so guard admin handlers with `@auth.requires_admin` (see §4).
- A page decorator written by the app, such as a splash page without a login,
  reuses `default_meta` (`appkit_user.authentication.templates`), `session_monitor()`
  and `default_fallback()` (`appkit_user.authentication.components`).

### Welcome, login and password-reset pages

- `create_welcome_page(layout, content=None, route=None, title="Willkommen")`
  registers the page that users awaiting approval are fenced to. `content` is
  the app's component (default `welcome_pending`); `logout_button()` signs out.
  Its `on_load` sends approved users home and anonymous ones to login.
- New OAuth users are created with `is_verified=False` and no roles when
  `require_admin_approval` is on. `is_pending_approval(user)` and
  `is_route_allowed_for_pending(path)` (`session_validation`) are the shared
  checks: `SessionFilter` and the page guard redirect to `welcome_route`,
  `require_session` answers 403, `@is_authenticated` redirects and
  `@requires_admin` denies. An OAuth login never sets `is_verified` itself;
  only an admin does (`UserState.approve_user` / `user_repo.approve`).
  Active admins get an email per new pending user
  (`schedule_pending_user_notification`).
- `create_login_page`, `create_password_reset_request_page` and
  `create_password_reset_confirm_page` take the app's page decorator factory as
  their first argument. It is called as `layout(route=..., title=..., on_load=...)`
  and returns a page decorator (`PageLayout` protocol in
  `appkit_user.user_management.pages`).

---

## 4. Protecting UI and handlers

```python
from appkit_user.authentication.components.components import (
    requires_admin,
    requires_authenticated,
    requires_role,
)
from appkit_user.authentication import decorators as auth

requires_admin(admin_menu(), fallback=rx.fragment())  # UI gate only
requires_role(editor_panel(), role="editor")


class MyState(rx.State):
    @rx.event
    @auth.is_authenticated  # server-side check; redirects to login
    async def save(self) -> AsyncGenerator: ...

    @rx.event
    @auth.requires_admin  # same name as the UI gate; import the module
    async def purge(self) -> AsyncGenerator: ...
```

UI gates hide markup; they are not authorization. Every state handler or REST
route that reads or writes protected data checks on the server
(`@is_authenticated`, `@requires_admin`, `RequiredSession`). Both decorators
check the session in the database on every call and only guard `async`
handlers; on a synchronous one they raise `TypeError` at import.

### Event access markers (`appkit_user.authentication.access`)

`SessionFilter` decides by the handler an event targets. The page path comes
from the client and can be faked, so it never opens a handler.

```python
from appkit_user.authentication.access import admin_state, public_event, public_state


@admin_state  # only admins run any handler of it or its substates
class ReportAdminState(rx.State):
    @rx.event
    @auth.requires_admin  # still guard every async handler
    async def delete_report(self, report_id: int) -> AsyncGenerator: ...


class LandingState(rx.State):
    @rx.event
    @public_event  # runs without a session, e.g. on a public landing page
    def set_newsletter_email(self, value: str) -> None: ...


@public_state  # every handler public; only for states that read no data
class FaqState(rx.State): ...
```

- Put markers below `@rx.event`.
- A state that cannot import appkit-user goes into `public_states` instead
  (`- my_app.pages.landing.*`). appkit_mantine states are public built in.
- A non-public event on a public route is dropped without a redirect and
  logged as a warning. That warning names the handler to mark.
- `session_filter_state: false` restores the old route check; then only the
  decorators protect events sent with a faked path.

---

## 5. Path prefix: cookie and browser storage

With `reflex.frontend_path: /knai`, several apps share one origin and therefore
one cookie jar and one `localStorage`. appkit-user derives distinct names:

| Item | Site root | Below `/knai` | Override |
| --- | --- | --- | --- |
| Session cookie | `reflex_session` | `knai_session` | `session_cookie_name` |
| Storage prefix | `""` | `knai_` | `storage_key_prefix` (`[A-Za-z0-9_]*`) |
| Auth token key | `_auth_token` | `knai__auth_token` | via prefix |
| OAuth state key | `_oauth_state` | `knai__oauth_state` | via prefix |
| Post-login redirect key | `login_redirect_to` | `knai_login_redirect_to` | via prefix |

**Every browser storage key in any app or package uses `app_storage_key()`:**

```python
from appkit_user.authentication.states import app_storage_key

# Define once, import in writer and reader
MY_RESULT_STORAGE_KEY = app_storage_key("my-result")


class MyState(rx.State):
    result: str = rx.LocalStorage(name=MY_RESULT_STORAGE_KEY, sync=True)


# JS writer (e.g. an OAuth popup) uses the same constant
rx.call_script(f"localStorage.setItem({json.dumps(MY_RESULT_STORAGE_KEY)}, data)")

mn.scroll_area.stateful(..., persist_key=app_storage_key("navbar_scroll_area"))
```

Rules:

- Never a literal `rx.LocalStorage(name="...")`, `rx.SessionStorage(name="...")`,
  `rx.Cookie(name="...")` or `localStorage.setItem("...")`.
- Names are resolved at import time and baked into the frontend export. Re-export
  after changing `frontend_path` or the prefix settings. Leftover unprefixed keys
  in the browser come from older builds or other apps and are harmless.
- Test import-time names in a fresh interpreter (`subprocess` that registers
  `AuthenticationConfiguration(..., storage_key_prefix="knai_")` before importing
  the state), not in-process. See `tests/test_auth_configuration.py`.
- Reflex-owned keys cannot be prefixed: sessionStorage `token`, localStorage
  `theme` / `last_compiled_theme`, `react-router-scroll-positions`.

---

## 6. Path prefix: routes, redirects, OAuth

- `self.router.url.path` carries the prefix and is client controlled. Compare
  routes via `strip_public_prefix(path)`; never authorize on it.
- `rx.redirect("/login")` and `rx.link(href="/login")` stay app relative; React
  Router adds the prefix. HTTP redirects in ASGI middleware use
  `public_path(LOGIN_ROUTE)`.
- `AuthenticationConfiguration.public_base_url` = `public_origin` + prefix
  (`https://x/knai`); not doubled when `server_url` already ends with it.
- OAuth `redirect_url` defaults to `<public_base_url>/oauth/<provider>/callback`.
  **Leave it unset.** An explicit value is used verbatim and skips the prefix;
  the callback then lands outside the app ("The server is configured with a
  public base URL of /knai/ ...").
- Register the prefixed callback at the provider. GitHub accepts any subpath of
  the registered URL, so registering the origin root covers all prefixes.
- MCP OAuth (appkit-assistant) uses its own callback `/assistant/mcp/callback`
  and handoff key `app_storage_key("mcp-oauth-result")`.

In-process tests switch the prefix with
`appkit_commons.testing.set_public_path_prefix(monkeypatch, "/knai")`.

---

## 7. Anti-Patterns

| Anti-pattern | Correct approach |
| --- | --- |
| `rx.LocalStorage(name="my-key")` | `rx.LocalStorage(name=app_storage_key("my-key"))` |
| Key string duplicated in JS and state | One module constant imported by both |
| `redirect_url: http://host/oauth/github/callback` in YAML | Leave unset; derived with prefix |
| `/knai/login` in `public_routes` | `/login` (matched app relative) |
| `router.url.path == "/login"` | `strip_public_prefix(router.url.path) == "/login"` |
| `rx.redirect(public_path("/login"))` | `rx.redirect("/login")` |
| UI gate (`requires_admin`) as the only check | Server-side `@requires_admin` / `RequiredSession` |
| Session cookie name hardcoded | `session_validation.session_cookie_name()` |
| Counting login failures in your own state or DB table | `get_login_throttle()` / `login_rate_limit` config |
| Trusting `X-Forwarded-For` / `client_ip` behind a proxy without config | Set `trusted_proxy_hops` to the trusted proxy count |
| `admin_only=True` as the only admin check on a page | Also `@requires_admin` on every admin event handler |
| Admin state without a class marker | `@admin_state` on the class, so sync setters are covered too |
| Route in `public_routes` for a page with its own handlers | Also mark those handlers public |
| Layout code (navbar, header) inside a reusable package | `template=` callable or a `PageLayout` passed in by the app |
| Setting `is_verified=True` during login | Only admins approve (`user_repo.approve`) |
| Approval on but no `create_welcome_page` call | Register it, or set `require_admin_approval: false` |
| `User(...)` in tests for an approved user without `is_verified=True` | Pass `is_verified=True`; the model default is pending |
| `auth_*` table definitions written in an app migration | `create_user_tables(op.get_bind())` |
| Admin account or password hash seeded in a migration | `appkit-user bootstrap-admin` |
| `@rx.page` for a page that needs a login | `@authenticated_page(route=..., template=...)` |
| `@authenticated_page` without `template` | Pass the app's layout, e.g. `template=app_template` |
