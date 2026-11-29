"""Servlet-filter-style session guard for Reflex WebSocket events.

This is the primary gate. It runs as a ``reflex.middleware.Middleware`` and is
consulted *before* the event's handler is resolved, so returning a non-``None``
``StateUpdate`` short-circuits the whole pipeline: ``on_load_internal`` never
runs, a protected page's ``on_load`` handlers never fire, and no page data is
fetched or serialised into a delta.

That ordering is the security property. The redirect that accompanies the
denial is *not* atomic — an ``ssr: false`` SPA still mounts the target route for
roughly one frame before the client processes the redirect — so an empty shell
may flash. Safety comes from NOT SENDING THE DATA, not from the redirect.

ACCESS MODEL. The filter decides by the handler an event targets, never by
the page path the client declares: Reflex builds ``state.router.url.path`` from
the ``asPath`` of the client's own ``router_data``, so a crafted socket client
can claim any route. An event passes without a session only when its handler
is marked public (see :mod:`appkit_user.authentication.access`). Every other
event needs a valid session, and an event on an ``admin_state`` needs an
admin, whatever path the client claims.

``AuthenticationConfiguration.session_filter_state`` switches this off. The
filter then lets every event on a public route pass, as older releases did,
and the per-handler decorators are the only gate for directly sent events.

Two kinds of events still look at the path:

* Page-load bookkeeping (``on_load_internal`` and its ``set_is_hydrated``) is
  allowed on a public route. It only queues the page's ``on_load`` handlers,
  and each of those passes this filter on its own.
* An event refused on a public route is dropped quietly instead of
  redirecting, so a public page never bounces its own visitor.

The user cached here is trusted for at most the session monitor interval. The
decorators :func:`~appkit_user.authentication.decorators.is_authenticated` and
:func:`~appkit_user.authentication.decorators.requires_admin` re-check the
session on every call and stay the enforcing layer, because this filter can be
switched off by configuration.

Known limitation: a short-circuit emits no delta, so the ``redirect_to`` the
denial records on :class:`LoginState` lives only server-side. That is enough for
the usual flow (the bounce to ``/login`` is a client-side navigation, which does
not re-hydrate), but a hard refresh in between makes the browser push its stale
``login_redirect_to`` back and the user lands on the homepage after logging in
instead of the page they asked for.

Wire it up once in the consumer app::

    from appkit_user.authentication.session_filter import install_session_filter

    install_session_filter(app)
"""

import logging
from typing import TYPE_CHECKING, Any, Final

import reflex as rx
from reflex.middleware import Middleware
from reflex.state import (
    BaseState,
    FrontendEventExceptionState,
    OnLoadInternalState,
    State,
    StateUpdate,
    UpdateVarsInternalState,
)
from reflex_base.constants import CompileVars
from reflex_base.event import Event
from reflex_base.registry import RegisteredEventHandler, RegistrationContext

from appkit_commons.public_path import strip_public_prefix
from appkit_user.authentication.access import is_admin_state, is_public_handler
from appkit_user.authentication.session_validation import (
    LOGIN_ROUTE,
    SessionStatus,
    SessionValidator,
    is_pending_approval,
    is_public_route,
    is_route_allowed_for_pending,
    is_session_filter_enabled,
    is_state_gating_enabled,
    public_state_patterns,
    safe_redirect_path,
    welcome_route,
)
from appkit_user.authentication.states import (
    AUTH_TOKEN_LOCAL_STORAGE_KEY,
    SESSION_COOKIE_NAME,
    LoginState,
    UserSession,
)

if TYPE_CHECKING:
    from reflex.app import App

logger = logging.getLogger(__name__)

# Reflex's generic per-state setter; never a bootstrap event on its own.
_SETVAR: Final = "setvar"
_HOME_ROUTE: Final = "/"


def _event_names(state_cls: type[BaseState], *handlers: str) -> set[str]:
    """Fully-qualified event names for handlers on a state class."""
    prefix = state_cls.get_full_name()
    return {f"{prefix}.{handler}" for handler in handlers}


def _bootstrap_events() -> frozenset[str]:
    """Internal events that must always pass the filter.

    Client-side storage — including the session cookie — reaches the backend
    *inside* the hydrate event. Blocking these would make the session
    unknowable and brick the app, so they are allowed unconditionally.
    Reflex >= 0.10 sends ``hydrate_and_load`` on every websocket (re)connect;
    ``hydrate`` stays for clients that still send it.
    """
    # FrontendEventExceptionState carries exactly one handler besides the
    # generic setter; read it off the class instead of hardcoding its name.
    exception_handlers = tuple(
        name for name in FrontendEventExceptionState.event_handlers if name != _SETVAR
    )
    return frozenset(
        _event_names(
            State,
            CompileVars.HYDRATE,
            CompileVars.HYDRATE_AND_LOAD,
            "set_is_hydrated",
        )
        | _event_names(UpdateVarsInternalState, "update_vars_internal")
        | _event_names(FrontendEventExceptionState, *exception_handlers)
    )


BOOTSTRAP_EVENTS: Final = _bootstrap_events()

# Allowed on a public route only. They queue the page's on_load handlers, which
# pass this filter one by one, and clear the loading flag afterwards.
PAGE_LOAD_EVENTS: Final = frozenset(
    _event_names(OnLoadInternalState, "on_load_internal", "set_is_hydrated")
)

_NOT_AUTHORIZED_MSG: Final = "Sie haben keine Berechtigung für diese Aktion."
# One toast for all events a page fires, not one per denied event.
_NOT_AUTHORIZED_TOAST_ID: Final = "appkit-not-authorized"


def _target(event: Event) -> RegisteredEventHandler | None:
    """The registered handler an event runs, or None if unknown.

    Read from the same registry the event processor dispatches from, so the
    filter judges exactly the handler that would run. Unknown events are
    treated as protected.
    """
    try:
        return RegistrationContext.get().event_handlers.get(event.name)
    except LookupError:
        return None


def _login_redirect(
    router_data: dict[str, Any], *, drop_credentials: bool = False
) -> StateUpdate:
    """Build the short-circuit update that bounces the client to the login page.

    ``set_is_hydrated(True)`` is mandatory: without it the client stays at
    ``is_hydrated == False`` forever and the loading cursor never clears.

    A short-circuit emits no delta (the processor only forwards
    ``update.delta`` when it is truthy), so clearing the token *server-side* is
    invisible to the browser. ``drop_credentials`` therefore wipes the dead
    token and cookie with explicit client-side events instead. It is off for
    :attr:`SessionStatus.ERROR`: the database is what failed, the credential is
    not known to be bad, and destroying it would turn a transient blip into a
    forced logout.

    Args:
        router_data: Router data of the event being short-circuited.
        drop_credentials: Whether to clear the browser's stored session token.

    Returns:
        The update that denies the event.
    """
    specs: list[Any] = []
    if drop_credentials:
        specs.append(rx.remove_local_storage(AUTH_TOKEN_LOCAL_STORAGE_KEY))
        specs.append(rx.remove_cookie(SESSION_COOKIE_NAME))
    specs.append(rx.redirect(LOGIN_ROUTE))
    specs.append(State.set_is_hydrated(True))
    return StateUpdate(events=Event.from_event_type(specs, router_data=router_data))


def _quiet_refusal(router_data: dict[str, Any]) -> StateUpdate:
    """Drop an event on a public page without navigating away from it."""
    specs = [State.set_is_hydrated(True)]
    return StateUpdate(events=Event.from_event_type(specs, router_data=router_data))


def _not_authorized(router_data: dict[str, Any]) -> StateUpdate:
    """Refuse an admin-only event of a signed-in non-admin."""
    specs = [
        rx.toast.error(
            _NOT_AUTHORIZED_MSG, id=_NOT_AUTHORIZED_TOAST_ID, position="top-right"
        )
    ]
    return StateUpdate(events=Event.from_event_type(specs, router_data=router_data))


def _welcome_redirect(router_data: dict[str, Any]) -> StateUpdate:
    """Short-circuit a pending user's event with a redirect to the welcome page.

    The session is valid, so the credentials stay; only the route is refused.
    """
    specs = [rx.redirect(welcome_route()), State.set_is_hydrated(True)]
    return StateUpdate(events=Event.from_event_type(specs, router_data=router_data))


class SessionFilter(Middleware):
    """Denies WebSocket events that arrive without a currently valid session."""

    def __init__(self, validator: SessionValidator | None = None) -> None:
        """Create the filter.

        Args:
            validator: Session validator to use; a default one is created when
                omitted. Injectable for tests.
        """
        self._validator = validator or SessionValidator()

    async def preprocess(
        self,
        app: "App",  # noqa: ARG002 - part of the Middleware contract
        state: BaseState,
        event: Event,
    ) -> StateUpdate | None:
        """Gate an incoming event.

        Args:
            app: The Reflex app (unused).
            state: The session root state.
            event: The event about to be processed.

        Returns:
            ``None`` to let the event through, or a ``StateUpdate`` that
            short-circuits it with a redirect to the login page.
        """
        try:
            return await self._evaluate(state, event)
        except Exception as e:
            # Fail closed: an unexpected error must not become an
            # authorization bypass, and must not escape into the event loop.
            logger.error("Session filter failed for event=%s: %s", event.name, e)
            return _login_redirect(event.router_data)

    async def _evaluate(self, state: BaseState, event: Event) -> StateUpdate | None:
        """Apply the filter rules to one event."""
        if not is_session_filter_enabled() or event.name in BOOTSTRAP_EVENTS:
            return None

        # Client-declared; see the ACCESS MODEL section of the module docstring.
        path = strip_public_prefix(state.router.url.path)
        on_public_route = is_public_route(path)
        target = _target(event)
        if self._is_exempt(event, target, on_public_route=on_public_route):
            return None

        user_session = await state.get_state(UserSession)
        # Cookie first, LocalStorage as fallback so sessions created before the
        # cookie existed keep working.
        token = user_session.session_cookie or user_session.auth_token

        # preprocess holds the exclusive per-session state lock, so a DB round
        # trip per event would serialize the session's whole event stream. A
        # cached expiry that has not been reached yet is authoritative.
        if not (token and user_session._has_unexpired_cache()):  # noqa: SLF001 - backend var helper, underscore is required by Reflex
            result = await self._validator.validate(
                session_id=token, user_id=user_session.user_id
            )
            if not result.is_valid:
                if on_public_route:
                    return self._drop_on_public_route(event, path)
                return await self._deny(state, user_session, path, result.status, event)
            user_session._cache_session(result)  # noqa: SLF001 - see above

        return self._fence_pending(user_session, path, event) or self._fence_admin(
            user_session, target, event
        )

    @staticmethod
    def _is_exempt(
        event: Event,
        target: RegisteredEventHandler | None,
        *,
        on_public_route: bool,
    ) -> bool:
        """Whether an event may run without a session."""
        if not is_state_gating_enabled():
            # Legacy route check: anything on a public route passes.
            return on_public_route
        if on_public_route and event.name in PAGE_LOAD_EVENTS:
            return True
        if target is None:
            return False
        patterns = public_state_patterns()
        return all(
            is_public_handler(state_cls, target.handler.fn, patterns)
            for state_cls in target.states
        )

    @staticmethod
    def _drop_on_public_route(event: Event, path: str) -> StateUpdate:
        """Refuse a non-public event on a public page without a redirect."""
        logger.warning(
            "Session filter dropped event=%s on public path=%s: no session and "
            "the handler is not public",
            event.name,
            path,
        )
        return _quiet_refusal(event.router_data)

    @staticmethod
    def _fence_admin(
        user_session: UserSession,
        target: RegisteredEventHandler | None,
        event: Event,
    ) -> StateUpdate | None:
        """Refuse an event on an admin-only state unless the user is an admin."""
        if target is None or not any(map(is_admin_state, target.states)):
            return None
        user = user_session.user
        if user is not None and user.is_admin and not is_pending_approval(user):
            return None
        logger.warning(
            "Session filter denied admin event=%s for user_id=%s",
            event.name,
            user_session.user_id,
        )
        return _not_authorized(event.router_data)

    @staticmethod
    def _fence_pending(
        user_session: UserSession, path: str, event: Event
    ) -> StateUpdate | None:
        """Keep a user awaiting admin approval on the welcome page."""
        if not is_pending_approval(user_session.user):
            return None
        if is_route_allowed_for_pending(path):
            return None
        logger.debug(
            "Session filter fenced pending user_id=%s from path=%s",
            user_session.user_id,
            path,
        )
        return _welcome_redirect(event.router_data)

    async def _deny(
        self,
        state: BaseState,
        user_session: UserSession,
        path: str,
        status: SessionStatus,
        event: Event,
    ) -> StateUpdate:
        """Log, tear the session down and short-circuit to the login page."""
        logger.warning(
            "Session filter denied path=%s status=%s user_id=%s",
            path,
            status.value,
            user_session.user_id,
        )
        session_is_known_bad = status is not SessionStatus.ERROR
        try:
            await self._clear_session(user_session, session_is_known_bad)
            await self._remember_path(state, path)
        except Exception as e:
            # The denial itself must never raise.
            logger.warning("Session teardown after denial failed: %s", e)
        return _login_redirect(event.router_data, drop_credentials=session_is_known_bad)

    async def _clear_session(
        self, user_session: UserSession, session_is_known_bad: bool
    ) -> None:
        """Drop the session, but only when it is known to be gone.

        On :attr:`SessionStatus.ERROR` the database is what failed, so the
        session was never *shown* to be invalid. Access is still denied
        (fail-closed), but the credential is left intact so a retry can
        succeed once the database recovers — the same stance
        :meth:`LoginState.check_auth` takes. Tearing it down here would let a
        single transient error log every active user out.

        Args:
            user_session: The session state to clear.
            session_is_known_bad: Whether validation actually proved the
                session absent or expired.
        """
        if not session_is_known_bad:
            return
        await user_session.terminate_session()  # type: ignore[operator]  # rx.event handler invoked directly

    async def _remember_path(self, state: BaseState, path: str) -> None:
        """Record the attempted path so login can send the user back to it.

        The path is client-supplied, so it is sanitised first: an unchecked
        value makes the post-login redirect an open redirect.
        """
        target = safe_redirect_path(path)
        if not target or target == _HOME_ROUTE:
            return
        login_state = await state.get_state(LoginState)
        login_state.redirect_to = target


def install_session_filter(app: rx.App) -> None:
    """Register the session filter on a Reflex app. Consumer apps call this once.

    Args:
        app: The Reflex app to guard.
    """
    app.add_middleware(SessionFilter())
