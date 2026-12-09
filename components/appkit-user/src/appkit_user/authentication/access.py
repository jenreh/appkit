"""Access markers for Reflex event handlers and states.

The session filter decides per event by the handler the event targets, never
by the page path the client declares:

* :func:`public_event` marks one handler that may run without a session,
  such as the login form or the OAuth callback.
* :func:`public_state` marks a state whose handlers may all run without a
  session. Use it only for states that read no protected data.
* :func:`admin_state` marks a state whose handlers, and those of its
  substates, only admins may run.

``AuthenticationConfiguration.public_states`` adds public states by dotted
class path (fnmatch globs), for states that cannot import this module.

This module must not import ``appkit_user.authentication.states``.
"""

import fnmatch
from collections.abc import Callable, Iterable
from typing import Any, Final

_PUBLIC_MARKER: Final = "__appkit_public_event__"

# Dotted class paths instead of classes, so a state that a hot reload
# recreates keeps its marker.
_PUBLIC_STATES: set[str] = set()
_ADMIN_STATES: set[str] = set()

# UI-only states of packages that cannot depend on appkit-user.
_BUILTIN_PUBLIC_STATES: Final = ("appkit_mantine.*",)

# rx.ComponentState.create() builds one class per component instance in this
# module, with the declared ComponentState subclass as its first base.
_DYNAMIC_STATE_MODULE: Final = "reflex.istate.dynamic"


def dotted_name(cls: type) -> str:
    """The class path that markers and ``public_states`` patterns match.

    A per-instance ComponentState class is named after the class it was
    declared as, so markers and patterns on that class cover its instances.
    """
    if cls.__module__ == _DYNAMIC_STATE_MODULE and cls.__bases__:
        cls = cls.__bases__[0]
    return f"{cls.__module__}.{cls.__qualname__}"


def public_event[F: Callable[..., Any]](func: F) -> F:
    """Let a handler run without a session. Place it below ``@rx.event``."""
    setattr(func, _PUBLIC_MARKER, True)
    return func


def public_state[C: type](cls: C) -> C:
    """Let every handler of this state run without a session.

    Substates are not included: each one is a separate state with its own
    handlers.
    """
    _PUBLIC_STATES.add(dotted_name(cls))
    return cls


def admin_state[C: type](cls: C) -> C:
    """Let only admins run the handlers of this state and its substates."""
    _ADMIN_STATES.add(dotted_name(cls))
    return cls


def is_public_handler(
    state_cls: type, func: Callable[..., Any], patterns: Iterable[str] = ()
) -> bool:
    """Whether ``func`` on ``state_cls`` may run without a session.

    Args:
        state_cls: The state the event targets.
        func: The handler function the event runs.
        patterns: Extra fnmatch patterns of public state class paths.
    """
    if getattr(func, _PUBLIC_MARKER, False):
        return True
    name = dotted_name(state_cls)
    if name in _PUBLIC_STATES:
        return True
    return any(
        fnmatch.fnmatchcase(name, pattern)
        for pattern in (*_BUILTIN_PUBLIC_STATES, *patterns)
    )


def is_admin_state(state_cls: type) -> bool:
    """Whether only admins may run the handlers of ``state_cls``."""
    return any(dotted_name(cls) in _ADMIN_STATES for cls in state_cls.__mro__)
