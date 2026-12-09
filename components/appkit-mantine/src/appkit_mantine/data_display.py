"""Mantine data display components."""

from typing import Any, Literal

import reflex as rx
from reflex.event import EventHandler
from reflex.vars.base import Var

from appkit_mantine.base import MantineInputComponentBase, MantineLayoutComponentBase


class Accordion(MantineLayoutComponentBase):
    """Mantine Accordion component."""

    tag = "Accordion"

    multiple: Var[bool]
    disable_collapse: Var[bool]
    """Prevents the open item from collapsing when its control is clicked.
    Only applies in single mode; has no effect when ``multiple`` is set."""
    value: Var[str | list[str]]
    default_value: Var[str | list[str]]
    transition_duration: Var[int]
    disable_chevron_rotation: Var[bool]
    chevron_position: Var[Literal["left", "right"]]
    chevron: Var[Any]
    order: Var[int]
    variant: Var[str]  # default, contained, filled, separated
    radius: Var[str | int]

    on_change: EventHandler[lambda value: [value]]


class AccordionItem(MantineLayoutComponentBase):
    """Mantine Accordion.Item component."""

    tag = "Accordion.Item"

    value: Var[str]


class AccordionControl(MantineLayoutComponentBase):
    """Mantine Accordion.Control component."""

    tag = "Accordion.Control"

    disabled: Var[bool]
    chevron: Var[Any]
    icon: Var[Any]


class AccordionPanel(MantineLayoutComponentBase):
    """Mantine Accordion.Panel component."""

    tag = "Accordion.Panel"


class Avatar(MantineLayoutComponentBase):
    """Mantine Avatar component."""

    tag = "Avatar"

    src: Var[str]
    alt: Var[str]
    radius: Var[str | int]
    size: Var[str | int]
    color: Var[str]
    variant: Var[str]  # filled, light, outline, transparent, white, default
    name: Var[str]
    allowed_initials_colors: Var[list[str]]


class AvatarGroup(MantineLayoutComponentBase):
    """Mantine Avatar.Group component."""

    tag = "Avatar.Group"

    spacing: Var[str | int]


class Badge(MantineLayoutComponentBase):
    """Mantine Badge component."""

    tag = "Badge"

    auto_contrast: Var[bool]
    circle: Var[bool]
    color: Var[str]
    full_width: Var[bool]
    gradient: Var[dict[str, Any]]
    left_section: Var[Any]
    radius: Var[str | int]
    right_section: Var[Any]
    size: Var[str | int]
    variant: Var[str]  # filled, light, outline, dot, transparent, default, white


class Card(MantineLayoutComponentBase):
    """Mantine Card component."""

    tag = "Card"

    shadow: Var[str]
    radius: Var[str | int]
    with_border: Var[bool]
    padding: Var[str | int]
    orientation: Var[Literal["horizontal", "vertical"]]


class CardSection(MantineLayoutComponentBase):
    """Mantine Card.Section component."""

    tag = "Card.Section"

    with_border: Var[bool]
    inherit_padding: Var[bool]


class Image(MantineLayoutComponentBase):
    """Mantine Image component."""

    tag = "Image"

    src: Var[str]
    fit: Var[Literal["cover", "contain", "fill", "none", "scale-down"]]
    fallback_src: Var[str]
    radius: Var[str | int]
    w: Var[str | int]
    h: Var[str | int]


class Paper(MantineLayoutComponentBase):
    """Mantine Paper component."""

    tag = "Paper"

    shadow: Var[str]
    radius: Var[str | int]
    with_border: Var[bool]


class Indicator(MantineLayoutComponentBase):
    """Mantine Indicator component."""

    tag = "Indicator"

    position: Var[str]
    offset: Var[int]
    inline: Var[bool]
    size: Var[str | int]
    color: Var[str]
    with_border: Var[bool]
    disabled: Var[bool]
    processing: Var[bool]
    z_index: Var[int | str]
    label: Var[str | Any]


class Timeline(MantineLayoutComponentBase):
    """Mantine Timeline component."""

    tag = "Timeline"

    active: Var[int]
    reverse_active: Var[bool]
    line_width: Var[int]
    bullet_size: Var[int]
    color: Var[str]
    radius: Var[str | int]
    align: Var[Literal["right", "left"]]


class TimelineItem(MantineLayoutComponentBase):
    """Mantine Timeline.Item component."""

    tag = "Timeline.Item"

    title: Var[str]
    bullet: Var[Any]
    bullet_size: Var[int]
    radius: Var[str | int]
    color: Var[str]
    line_variant: Var[Literal["solid", "dashed", "dotted"]]
    opposite: Var[Any]
    """Content rendered on the opposite side of the timeline. When any item
    sets it, the timeline switches to a centered layout with content on both
    sides of the line."""
    alternate: Var[bool]
    """Switches the position of content and ``opposite`` for this item."""


class NumberFormatter(MantineInputComponentBase):
    """Mantine NumberFormatter wrapper for Reflex.

    See: https://mantine.dev/core/number-formatter/

    This component formats numeric input according to provided parser/formatter
    and exposes on_change receiving the parsed value.
    """

    tag = "NumberFormatter"
    alias = "MantineNumberFormatter"

    # Formatting/parser behavior
    allow_negative: Var[bool] = True
    decimal_scale: Var[int] = None
    decimal_separator: Var[str] = "."
    fixed_decimal_scale: Var[bool] = False
    prefix: Var[str] = None
    suffix: Var[str] = None
    thousand_separator: Var[str | bool] = ","
    thousands_group_style: Var[Literal["thousand", "lakh", "wan", "none"]] = "none"


class Kbd(MantineLayoutComponentBase):
    """Mantine Kbd component — keyboard key display.

    https://mantine.dev/core/kbd/
    """

    tag = "Kbd"

    size: Var[str | int] = None


class ColorSwatch(MantineLayoutComponentBase):
    """Mantine ColorSwatch component — displays a color sample.

    https://mantine.dev/core/color-swatch/
    """

    tag = "ColorSwatch"

    color: Var[str] = None
    radius: Var[str | int] = None
    size: Var[str | int] = None
    with_shadow: Var[bool] = None


class ThemeIcon(MantineLayoutComponentBase):
    """Mantine ThemeIcon component — colored icon container.

    https://mantine.dev/core/theme-icon/
    """

    tag = "ThemeIcon"

    color: Var[str] = None
    gradient: Var[dict] = None
    radius: Var[str | int] = None
    size: Var[str | int] = None
    variant: Var[str] = None
    auto_contrast: Var[bool] = None


class Spoiler(MantineLayoutComponentBase):
    """Mantine Spoiler component — expandable content with show/hide toggle.

    https://mantine.dev/core/spoiler/
    """

    tag = "Spoiler"

    show_label: Var[Any] = None
    """Label for the show more button (required)."""

    hide_label: Var[Any] = None
    """Label for the hide button (required)."""

    max_height: Var[int] = None
    default_expanded: Var[bool] = None
    expanded: Var[bool] = None
    transition_duration: Var[int] = None
    show_aria_label: Var[str] = None
    hide_aria_label: Var[str] = None

    on_expanded_change: EventHandler[lambda expanded: [expanded]] = None


class BackgroundImage(MantineLayoutComponentBase):
    """Mantine BackgroundImage component — div with background image.

    https://mantine.dev/core/background-image/
    """

    tag = "BackgroundImage"

    src: Var[str] = None
    radius: Var[str | int] = None


class DataList(MantineLayoutComponentBase):
    """Mantine DataList — semantic label/value pairs (``dl``/``dt``/``dd``).

    https://mantine.dev/core/data-list/ (Mantine 9.4)
    """

    tag = "DataList"

    gap: Var[str | int] = None
    label_width: Var[str | int] = None
    orientation: Var[Literal["horizontal", "vertical"]] = None
    size: Var[str | int] = None
    with_divider: Var[bool] = None


class DataListItem(MantineLayoutComponentBase):
    """Mantine DataList.Item — a single label/value pair."""

    tag = "DataList.Item"


class DataListItemLabel(MantineLayoutComponentBase):
    """Mantine DataList.ItemLabel — the ``dt`` label element."""

    tag = "DataList.ItemLabel"


class DataListItemValue(MantineLayoutComponentBase):
    """Mantine DataList.ItemValue — the ``dd`` value element."""

    tag = "DataList.ItemValue"


class EmptyState(MantineLayoutComponentBase):
    """Mantine EmptyState — placeholder for "no data" situations.

    https://mantine.dev/core/empty-state/ (Mantine 9.4)
    """

    tag = "EmptyState"

    align: Var[Literal["center", "left", "right"]] = None
    color: Var[str] = None
    description: Var[Any] = None
    icon: Var[Any] = None
    size: Var[str | int] = None
    title: Var[Any] = None
    with_indicator_background: Var[bool] = None
    variant: Var[Literal["filled", "light"]] = None


class EmptyStateIndicator(MantineLayoutComponentBase):
    """Mantine EmptyState.Indicator — icon/illustration wrapper."""

    tag = "EmptyState.Indicator"


class EmptyStateTitle(MantineLayoutComponentBase):
    """Mantine EmptyState.Title — title element."""

    tag = "EmptyState.Title"


class EmptyStateDescription(MantineLayoutComponentBase):
    """Mantine EmptyState.Description — description text wrapper."""

    tag = "EmptyState.Description"


class EmptyStateActions(MantineLayoutComponentBase):
    """Mantine EmptyState.Actions — action buttons container."""

    tag = "EmptyState.Actions"


#### Factory functions for easier imports and usage


PersonaPresenceStatus = Literal[
    "none",
    "available",
    "away",
    "busy",
    "do-not-disturb",
    "offline",
    "out-of-office",
    "blocked",
    "unknown",
]


class Persona(MantineLayoutComponentBase):
    """Mantine Persona — avatar, presence badge and up to four text lines
    (Mantine 9.9).

    ``presence`` is a status string or ``{"status": ..., "outOfOffice": True}``.

    https://mantine.dev/core/persona/
    """

    tag = "Persona"

    name: Var[str] = None
    """Primary text; also used for avatar initials."""

    secondary_text: Var[Any] = None
    tertiary_text: Var[Any] = None
    quaternary_text: Var[Any] = None
    avatar: Var[dict[str, Any] | Any] = None
    """Avatar props (``{"src": ..., "color": ...}``) or a custom component."""

    presence: Var[PersonaPresenceStatus | dict[str, Any]] = None
    labels: Var[dict[str, str]] = None
    """Accessible presence labels keyed by status (and ``outOfOffice``)."""

    presence_only: Var[bool] = None
    """Render only the presence badge, without avatar."""

    size: Var[str] = None
    text_position: Var[Literal["after", "before", "below"]] = None
    text_alignment: Var[Literal["start", "center"]] = None
    radius: Var[str | int] = None


class PersonaAvatar(Avatar):
    """Mantine ``Persona.Avatar`` — avatar slot for custom Persona layouts."""

    tag = "Persona.Avatar"


class PersonaPresence(MantineLayoutComponentBase):
    """Mantine ``Persona.Presence`` — standalone presence badge."""

    tag = "Persona.Presence"

    presence: Var[PersonaPresenceStatus | dict[str, Any]] = None
    labels: Var[dict[str, str]] = None


class PersonaText(MantineLayoutComponentBase):
    """Mantine ``Persona.Text`` — text line of a custom Persona layout."""

    tag = "Persona.Text"

    level: Var[Literal[1, 2, 3, 4]] = None


class Stat(MantineLayoutComponentBase):
    """Mantine Stat — key metric with label, value, trend and loading state
    (Mantine 9.9).

    ``diff`` is the trend delta; positive renders an up indicator.

    https://mantine.dev/core/stat/
    """

    tag = "Stat"

    label: Var[Any] = None
    value: Var[int | float | str] = None
    decimal_scale: Var[int] = None
    fixed_decimal_scale: Var[bool] = None
    decimal_separator: Var[str] = None
    thousand_separator: Var[str | bool] = None
    prefix: Var[Any] = None
    suffix: Var[Any] = None
    formatter: Var[Any] = None
    """JS function ``(value) => ReactNode`` replacing number formatting."""

    diff: Var[int | float] = None
    diff_formatter: Var[Any] = None
    diff_labels: Var[dict[str, str]] = None
    """Accessible labels: ``increase``, ``decrease``, ``neutral``."""

    with_diff_icon: Var[bool] = None
    animate: Var[bool] = None
    """Animate numeric value changes with RollingNumber."""

    animation_duration: Var[int] = None
    loading: Var[bool] = None
    color: Var[str] = None
    icon: Var[Any] = None
    size: Var[str] = None


class StatLabel(MantineLayoutComponentBase):
    """Mantine ``Stat.Label``."""

    tag = "Stat.Label"


class StatValue(MantineLayoutComponentBase):
    """Mantine ``Stat.Value``."""

    tag = "Stat.Value"

    prefix: Var[Any] = None
    suffix: Var[Any] = None


class StatDiff(MantineLayoutComponentBase):
    """Mantine ``Stat.Diff`` — trend indicator."""

    tag = "Stat.Diff"

    value: Var[int | float] = None
    formatter: Var[Any] = None
    with_icon: Var[bool] = None
    labels: Var[dict[str, str]] = None


class StatIcon(MantineLayoutComponentBase):
    """Mantine ``Stat.Icon``."""

    tag = "Stat.Icon"


class StatCountdown(MantineLayoutComponentBase):
    """Mantine ``Stat.Countdown`` — counts down to a target time.

    ``value`` is a target timestamp in milliseconds since the epoch.
    """

    tag = "Stat.Countdown"

    value: Var[int | float | Any] = None
    format: Var[str] = None
    """dayjs-style format (``D``, ``H``, ``m``, ``s``, ``S``), default
    ``"HH:mm:ss"``; escape literals with ``[...]``."""

    label: Var[Any] = None
    prefix: Var[Any] = None
    suffix: Var[Any] = None
    color: Var[str] = None
    icon: Var[Any] = None
    size: Var[str] = None

    on_finish: EventHandler[rx.event.no_args_event_spec] = None
    on_tick: EventHandler[lambda remaining_ms: [remaining_ms]] = None
    """Called with the remaining milliseconds."""


class QRCode(MantineLayoutComponentBase):
    """Mantine QRCode — SVG QR code without extra dependencies (Mantine 9.9).

    https://mantine.dev/core/qr-code/
    """

    tag = "QRCode"

    value: Var[str] = None
    """Encoded content (required)."""

    size: Var[str | int] = None
    error_correction_level: Var[Literal["L", "M", "Q", "H"]] = None
    """Use ``"H"`` with a ``logo`` overlay."""

    color: Var[str] = None
    margin: Var[int] = None
    """Quiet zone in modules."""

    logo: Var[Any] = None
    """Component rendered in the center of the code."""


class PersonaNamespace(rx.ComponentNamespace):
    """Namespace for Persona components."""

    __call__ = staticmethod(Persona.create)
    avatar = staticmethod(PersonaAvatar.create)
    presence = staticmethod(PersonaPresence.create)
    text = staticmethod(PersonaText.create)


class StatNamespace(rx.ComponentNamespace):
    """Namespace for Stat components."""

    __call__ = staticmethod(Stat.create)
    label = staticmethod(StatLabel.create)
    value = staticmethod(StatValue.create)
    diff = staticmethod(StatDiff.create)
    icon = staticmethod(StatIcon.create)
    countdown = staticmethod(StatCountdown.create)


class DataListNamespace(rx.ComponentNamespace):
    """Namespace for DataList components."""

    __call__ = staticmethod(DataList.create)
    item = staticmethod(DataListItem.create)
    item_label = staticmethod(DataListItemLabel.create)
    item_value = staticmethod(DataListItemValue.create)


class EmptyStateNamespace(rx.ComponentNamespace):
    """Namespace for EmptyState components."""

    __call__ = staticmethod(EmptyState.create)
    indicator = staticmethod(EmptyStateIndicator.create)
    title = staticmethod(EmptyStateTitle.create)
    description = staticmethod(EmptyStateDescription.create)
    actions = staticmethod(EmptyStateActions.create)


class AccordionNamespace(rx.ComponentNamespace):
    """Namespace for Accordion components."""

    __call__ = staticmethod(Accordion.create)
    item = staticmethod(AccordionItem.create)
    control = staticmethod(AccordionControl.create)
    panel = staticmethod(AccordionPanel.create)


class AvatarNamespace(rx.ComponentNamespace):
    """Namespace for Avatar components."""

    __call__ = staticmethod(Avatar.create)
    group = staticmethod(AvatarGroup.create)


class CardNamespace(rx.ComponentNamespace):
    """Namespace for Card components."""

    __call__ = staticmethod(Card.create)
    section = staticmethod(CardSection.create)


class TimelineNamespace(rx.ComponentNamespace):
    """Namespace for Timeline components."""

    __call__ = staticmethod(Timeline.create)
    item = staticmethod(TimelineItem.create)


accordion = AccordionNamespace()
avatar = AvatarNamespace()
background_image = BackgroundImage.create
badge = Badge.create
card = CardNamespace()
color_swatch = ColorSwatch.create
data_list = DataListNamespace()
empty_state = EmptyStateNamespace()
image = Image.create
indicator = Indicator.create
kbd = Kbd.create
number_formatter = NumberFormatter.create
paper = Paper.create
persona = PersonaNamespace()
qr_code = QRCode.create
spoiler = Spoiler.create
stat = StatNamespace()
theme_icon = ThemeIcon.create
timeline = TimelineNamespace()
