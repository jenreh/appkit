"""Per-handler authorization for Reflex event handlers.

The guards check the caller's session against the database on every call
(:class:`SessionValidator`), never the cached ``authenticated_user``. A session
that was deleted (logout elsewhere, password reset, demotion), has expired or
belongs to a deactivated user stops working at once, and admin rights are
read fresh. This is the enforcing layer; the session filter in front of it can
be switched off by configuration.
"""

import inspect
import logging
from collections.abc import Callable
from functools import wraps
from typing import Any, Final

import reflex as rx
from reflex.event import EventSpec
from reflex.istate.proxy import StateProxy

from appkit_commons.public_path import strip_public_prefix
from appkit_user.authentication.session_validation import (
    SessionStatus,
    SessionValidator,
    is_pending_approval,
    safe_redirect_path,
    welcome_route,
)
from appkit_user.authentication.states import LoginState, UserSession

logger = logging.getLogger(__name__)

# Set on every guarded handler, so tests can assert that a handler is guarded.
GUARD_ATTRIBUTE: Final = "__appkit_guard__"

_NOT_AUTHORIZED_MSG: Final = "Sie haben keine Berechtigung für diese Aktion."
_CHECK_FAILED_MSG: Final = (
    "Ihre Anmeldung konnte nicht geprüft werden. Bitte versuchen Sie es erneut."
)
_HOME_ROUTE: Final = "/"

_VALIDATOR: Final = SessionValidator()


async def _send_to_login(state: Any, login_state: LoginState) -> EventSpec:
    """Drop the caller's dead session and send them to the login page."""
    if login_state.session_cookie or login_state.auth_token:
        user_session = await state.get_state(UserSession)
        await user_session.terminate_session()  # type: ignore[operator]  # rx.event handler invoked directly
    # Set after the teardown, which resets LoginState.
    target = safe_redirect_path(strip_public_prefix(login_state.router.url.path))
    if target and target not in (_HOME_ROUTE, login_state.login_route):
        login_state.redirect_to = target
    return rx.redirect(login_state.login_route)


async def _denial(
    state: Any, handler_name: str, *, admin: bool
) -> tuple[bool, EventSpec | None]:
    """Whether the caller must be refused, and the event to answer with.

    Args:
        state: The state the handler runs on.
        handler_name: Name of the guarded handler, for the log.
        admin: Whether the handler needs admin rights.

    Returns:
        ``(denied, event)``; ``event`` is only meaningful when ``denied``.
    """
    login_state = await state.get_state(LoginState)
    token = login_state.session_cookie or login_state.auth_token
    result = await _VALIDATOR.validate(token, login_state.user_id)

    if result.status is SessionStatus.ERROR:
        # Fail closed, but keep the credential: the database failed, not it.
        logger.warning("Session check failed, refusing '%s'", handler_name)
        return True, rx.toast.error(_CHECK_FAILED_MSG, position="top-right")
    if not result.is_valid or result.user is None:
        logger.debug(
            "No valid session (%s) for '%s', redirecting to login.",
            result.status.value,
            handler_name,
        )
        return True, await _send_to_login(state, login_state)

    login_state._cache_session(result)  # noqa: SLF001 - backend var helper, underscore is required by Reflex
    user = result.user
    if is_pending_approval(user):
        logger.debug("User awaits approval, redirecting to welcome page.")
        return True, rx.redirect(welcome_route())
    if admin and not user.is_admin:
        logger.warning(
            "Non-admin user_id=%s denied admin action '%s'",
            user.user_id,
            handler_name,
        )
        return True, rx.toast.error(_NOT_AUTHORIZED_MSG, position="top-right")
    return False, None


async def _check(
    state: Any, handler_name: str, *, admin: bool
) -> tuple[bool, EventSpec | None]:
    """Run :func:`_denial`, holding the state lock in a background task."""
    if isinstance(state, StateProxy) and not state._is_mutable():  # noqa: SLF001 - Reflex has no public check
        async with state:
            return await _denial(state, handler_name, admin=admin)
    return await _denial(state, handler_name, admin=admin)


def _guard[F: Callable[..., Any]](func: F, *, admin: bool, decorator: str) -> F:
    """Wrap an async handler so it only runs for an authorized caller."""
    name = func.__name__

    if inspect.isasyncgenfunction(func):

        @wraps(func)
        async def async_gen_wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
            denied, event = await _check(self, name, admin=admin)
            if denied:
                yield event
                return
            async for item in func(self, *args, **kwargs):
                yield item

        wrapper: Any = async_gen_wrapper
    elif inspect.iscoroutinefunction(func):

        @wraps(func)
        async def async_wrapper(self: Any, *args: Any, **kwargs: Any) -> Any:
            denied, event = await _check(self, name, admin=admin)
            if denied:
                return event
            return await func(self, *args, **kwargs)

        wrapper = async_wrapper
    else:
        # A synchronous handler cannot await the session check, so there is no
        # way to enforce it. Refuse loudly at import time rather than leave the
        # handler decorated but unguarded.
        msg = (
            f"@{decorator} cannot guard the synchronous handler '{name}'. "
            f"Declare it as 'async def' so the session can be validated "
            f"before the body runs."
        )
        raise TypeError(msg)

    setattr(wrapper, GUARD_ATTRIBUTE, decorator)
    logger.debug("Guarding '%s' with @%s", name, decorator)
    return wrapper  # type: ignore[no-any-return]


def is_authenticated[F: Callable[..., Any]](func: F) -> F:
    """Allow the event only for a signed-in, active and approved user.

    Place it below ``@rx.event``. Anonymous callers and dead sessions are sent
    to the login page, users awaiting approval to the welcome page.
    """
    return _guard(func, admin=False, decorator="is_authenticated")


def requires_admin[F: Callable[..., Any]](func: F) -> F:
    """Allow the event only for a signed-in, active and approved admin.

    Place it below ``@rx.event``. Render-layer gating (``rx.cond``,
    ``admin_only`` templates) only affects what renders, not whether a handler
    runs. Authenticated non-admins get a permission error and the handler body
    never executes.
    """
    return _guard(func, admin=True, decorator="requires_admin")
