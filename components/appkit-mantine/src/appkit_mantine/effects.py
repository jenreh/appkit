"""Mantine visual effect components: CompareSlider and Tilt (Mantine 9.9)."""

from __future__ import annotations

from typing import Any, Literal

import reflex as rx
from reflex.event import EventHandler
from reflex.vars.base import Var

from appkit_mantine.base import MantineLayoutComponentBase


class CompareSlider(MantineLayoutComponentBase):
    """Mantine CompareSlider — before/after reveal slider.

    ``before`` and ``after`` take any component, usually two images of the
    same size.

    https://mantine.dev/core/compare-slider/
    """

    tag = "CompareSlider"

    before: Var[Any] = None
    after: Var[Any] = None
    orientation: Var[Literal["horizontal", "vertical"]] = None
    position: Var[int | float] = None
    """Controlled divider position in percent (0-100)."""

    default_position: Var[int | float] = None
    handle: Var[Any] = None
    """Custom handle component."""

    with_handle: Var[bool] = None
    change_position_on_hover: Var[bool] = None
    """Move the divider with the pointer instead of dragging."""

    keyboard_step: Var[int | float] = None
    transition: Var[bool | int] = None
    """Animate position changes; a number sets the duration in ms."""

    disabled: Var[bool] = None
    aria_label: Var[str] = None

    on_position_change: EventHandler[lambda position: [position]] = None


class Tilt(MantineLayoutComponentBase):
    """Mantine Tilt — 3D tilt on pointer or device orientation.

    Respects ``prefers-reduced-motion``. Use ``mn.tilt.layer`` children for
    parallax depth.

    https://mantine.dev/core/tilt/
    """

    tag = "Tilt"

    radius: Var[str | int] = None
    max_rotate: Var[int | float] = None
    """Maximum rotation in degrees."""

    perspective: Var[int | str] = None
    transition_duration: Var[int] = None
    reset_transition_duration: Var[int] = None
    track_window: Var[bool] = None
    """Track the pointer over the whole window, not just the element."""

    reset_on_leave: Var[bool] = None
    with_glare: Var[bool] = None


class TiltLayer(MantineLayoutComponentBase):
    """Mantine ``Tilt.Layer`` — parallax layer inside a Tilt."""

    tag = "Tilt.Layer"

    depth: Var[int | float] = None
    """How far the layer shifts with the tilt: ``0`` static, ``1`` full
    (default 1)."""

    shift: Var[int | float] = None
    """Shift in px at the edges when ``depth=1`` (default 20)."""


class TiltNamespace(rx.ComponentNamespace):
    """Namespace exposing ``tilt`` and ``tilt.layer``."""

    __call__ = staticmethod(Tilt.create)
    layer = staticmethod(TiltLayer.create)


compare_slider = CompareSlider.create
tilt = TiltNamespace()
