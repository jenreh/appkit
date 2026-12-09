# Data Display Reference

## Contents

- Accordion
- Avatar
- Badge
- Card
- Image, BackgroundImage
- Paper
- Indicator
- Timeline
- NumberFormatter, RollingNumber
- ThemeIcon, ColorSwatch
- Kbd
- Spoiler
- Button, ActionIcon
- CloseButton, UnstyledButton
- Tooltip, HoverCard

For status feedback (Alert, Notification, Progress, Skeleton, Loader) → see [references/feedback.md](feedback.md)
- Persona
- Stat (and Stat.Countdown)
- QRCode

## Accordion

```python
mn.accordion(
    mn.accordion.item(
        mn.accordion.control("Section 1"),
        mn.accordion.panel("Content for section 1"),
        value="section-1",
    ),
    mn.accordion.item(
        mn.accordion.control("Section 2"),
        mn.accordion.panel("Content for section 2"),
        value="section-2",
    ),
    multiple=True,
    variant="separated",
)
```

Props: `multiple`, `value`, `default_value`, `transition_duration`,
`chevron_position`, `variant` (`"default"`, `"contained"`, `"filled"`, `"separated"`),
`disable_collapse` (single mode only: the open item cannot be
collapsed by clicking its control again; no effect when `multiple` is set),
`on_change`.

> [Mantine docs — Accordion](https://mantine.dev/core/accordion/)

## Avatar

```python
mn.avatar(src="/img/photo.jpg", alt="User", size="lg", radius="xl")

# Group
mn.avatar.group(
    mn.avatar(src="/img/1.jpg"),
    mn.avatar(src="/img/2.jpg"),
    mn.avatar(name="John Doe"),  # initials auto-generated
    spacing="sm",
)
```

Props: `src`, `alt`, `radius`, `size`, `color`, `variant`, `name`, `allowed_initials_colors`.

> [Mantine docs — Avatar](https://mantine.dev/core/avatar/)

## Badge

Status indicator, label, or count chip.

```python
mn.badge("New", color="blue", variant="light", size="md", radius="sm")
mn.badge("99+", color="red", variant="filled", circle=True)  # circular badge
mn.badge(
    "Premium",
    variant="gradient",
    gradient={"from": "indigo", "to": "cyan"},
    left_section=rx.icon("star", size=12),
)
```

Variants: `filled`, `light`, `outline`, `dot`, `transparent`, `default`, `white`.

Props: `color`, `variant`, `size`, `radius`, `gradient`, `circle`, `full_width`,
`auto_contrast`, `left_section`, `right_section`.

> [Mantine docs — Badge](https://mantine.dev/core/badge/)

## Card

```python
mn.card(
    mn.card.section(mn.image(src="/img/banner.jpg", h=160), with_border=True),
    mn.text("Card title", fw=500),
    mn.text("Description", size="sm", c="dimmed"),
    shadow="sm",
    padding="lg",
    radius="md",
    with_border=True,
    orientation="vertical",  # "vertical" (default) | "horizontal"
)
```

Card props: `shadow`, `radius`, `with_border`, `padding`, `orientation`.
Card.Section props: `with_border`, `inherit_padding`.

> [Mantine docs — Card](https://mantine.dev/core/card/)

## Image

```python
mn.image(
    src="/img/photo.jpg",
    fit="cover",
    radius="md",
    w=200,
    h=150,
    fallback_src="/img/placeholder.jpg",
)
```

Props: `src`, `fit`, `fallback_src`, `radius`, `w`, `h`.

> [Mantine docs — Image](https://mantine.dev/core/image/)

## BackgroundImage

Renders any element with a background image (covers, hero blocks).

```python
mn.background_image(
    mn.center(mn.title("Welcome", c="white"), h="100%"),
    src="/img/hero.jpg",
    h=300,
    radius="md",
)
```

Props: `src`, `radius`.

> [Mantine docs — BackgroundImage](https://mantine.dev/core/background-image/)

## Paper

```python
mn.paper(
    mn.text("Elevated content"),
    shadow="md",
    radius="md",
    with_border=True,
    p="xl",
)
```

Props: `shadow`, `radius`, `with_border`.

> [Mantine docs — Paper](https://mantine.dev/core/paper/)

## Indicator

```python
mn.indicator(
    mn.avatar(src="/img/user.jpg"),
    color="green",
    size=12,
    processing=True,  # pulsing animation
)
```

Props: `position`, `offset`, `inline`, `size`, `color`, `with_border`,
`disabled`, `processing`, `label`.

> [Mantine docs — Indicator](https://mantine.dev/core/indicator/)

## Timeline

```python
mn.timeline(
    mn.timeline.item(title="Created", bullet=rx.icon("git-branch")),
    mn.timeline.item(title="In Review", bullet=rx.icon("message-circle")),
    mn.timeline.item(title="Merged", bullet=rx.icon("git-merge")),
    active=1,
    bullet_size=24,
)
```

Timeline props: `active`, `reverse_active`, `line_width`, `bullet_size`, `color`, `align`.
Timeline.Item props: `title`, `bullet`, `bullet_size`, `color`, `line_variant`,
`opposite` (content on the opposite side of the line; any item
setting it switches the timeline to a centered two-sided layout),
`alternate` (swaps content and `opposite` for this item).

```python
# Centered layout with timestamps on the opposite side
mn.timeline(
    mn.timeline.item(
        rx.text("Repository initialized"),
        title="Kickoff",
        opposite=mn.text("09:00", size="xs", c="dimmed"),
    ),
    mn.timeline.item(
        rx.text("Released to production"),
        title="Release",
        opposite=mn.text("16:45", size="xs", c="dimmed"),
    ),
    active=1,
    maw="320px",  # see note below
)
```

`alternate=True` on a single item swaps that item's content and `opposite`
(useful for a zig-zag timeline). It is a per-item prop, never set on the root.

**Width gotcha:** the centered layout is a grid of
`minmax(0,1fr) auto minmax(0,1fr)`, so both sides always claim half the
container. In a wide card the opposite column stretches and its right-aligned
content ends up far from the line, which looks broken but is Mantine's intended
behaviour. Cap the timeline with `maw` (e.g. `maw="320px"`) instead of trying to
style the columns.

> [Mantine docs — Timeline](https://mantine.dev/core/timeline/)

## NumberFormatter

Display-only formatted numbers (not an input).

```python
mn.number_formatter(
    value=1234567.89,
    prefix="$",
    thousand_separator=",",
    decimal_scale=2,
)
```

Props: `allow_negative`, `decimal_scale`, `decimal_separator`, `fixed_decimal_scale`,
`prefix`, `suffix`, `thousand_separator`, `thousands_group_style`.

> [Mantine docs — NumberFormatter](https://mantine.dev/core/number-formatter/)

## RollingNumber

Animated counter that "rolls" when the value changes.

```python
mn.rolling_number(
    value=State.live_count,
    fz="xl",
    fw=700,
    animation_duration=500,
    thousand_separator=".",
    decimal_separator=",",
)
```

Props: `value` (number), `animation_duration` (ms), `timing_function`,
`decimal_scale`, `fixed_decimal_scale`, `decimal_separator`, `thousand_separator`,
`prefix`, `suffix`, `tabular_numbers`, `with_live_region`, plus style props
(`fz`, `fw`, `c`).

> [Mantine docs — RollingNumber](https://mantine.dev/core/rolling-number/)

## ThemeIcon

Colored icon container — fixed-size box around an icon.

```python
mn.theme_icon(
    rx.icon("check"),
    size="lg",
    radius="xl",
    color="green",
    variant="filled",  # "filled" | "light" | "outline" | "default" | "gradient" | "white" | "transparent"
    gradient={"from": "teal", "to": "lime", "deg": 105},
)
```

Props: `size`, `radius`, `color`, `variant`, `gradient`, `auto_contrast`.

> [Mantine docs — ThemeIcon](https://mantine.dev/core/theme-icon/)

## ColorSwatch

Solid-color circular swatch — for palettes, color pickers, indicators.

```python
mn.color_swatch(color="#fa5252", size=24, radius="xl", with_shadow=True)
```

Props: `color`, `size`, `radius`, `with_shadow`.

> [Mantine docs — ColorSwatch](https://mantine.dev/core/color-swatch/)

## Kbd

Renders a keyboard key (`<kbd>`).

```python
mn.group(
    mn.kbd("⌘"),
    mn.text("+", c="dimmed"),
    mn.kbd("K"),
    gap=4,
)
```

Props: `size`, plus standard layout props.

> [Mantine docs — Kbd](https://mantine.dev/core/kbd/)

## Spoiler

Collapses long content with show-more/show-less toggle.

```python
mn.spoiler(
    rx.text(State.long_text),
    max_height=120,
    show_label="Show more",
    hide_label="Hide",
    expanded=State.expanded,
    on_expanded_change=State.set_expanded,
    transition_duration=200,
)
```

Props: `max_height`, `show_label`, `hide_label`, `default_expanded`, `expanded`,
`transition_duration`, `show_aria_label`, `hide_aria_label`,
`on_expanded_change` (receives `bool`).

> [Mantine docs — Spoiler](https://mantine.dev/core/spoiler/)

## Button

```python
mn.button(
    "Click me",
    variant="filled",  # filled, light, subtle, outline, default, gradient, link
    color="blue",
    size="md",
    radius="md",
    loading=State.is_loading,
    disabled=State.is_disabled,
    data_disabled=True,  # visually disabled but keeps pointer events (for Tooltip wrapping)
    left_section=rx.icon("download"),
    full_width=True,
    on_click=State.handle_click,
)
```

Gradient button:

```python
mn.button(
    "Upgrade",
    variant="gradient",
    gradient={"from": "indigo", "to": "cyan", "deg": 45},
)
```

Props: `variant`, `color`, `size`, `radius`, `gradient`, `disabled`, `data_disabled`,
`loading`, `loader_props`, `full_width`, `justify`, `left_section`, `right_section`,
`component`, `type`, `on_click`.

> `data_disabled=True` vs `disabled=True`: `disabled` blocks pointer events entirely (Tooltip won't show); `data_disabled` keeps them active so a wrapping Tooltip still fires.
>
> [Mantine docs — Button](https://mantine.dev/core/button/)

## ActionIcon

Icon-only button.

```python
mn.action_icon(
    rx.icon("settings"),
    variant="subtle",
    size="lg",
    on_click=State.open_settings,
)
```

Props: `variant`, `color`, `size`, `radius`, `gradient`, `auto_contrast`,
`loading`, `loader_props`, `disabled`, `data_disabled`, `component`, `type`,
`aria_label` (always set one: the button has no text), `on_click`.
Group: `mn.action_icon.group(icon1, icon2, orientation="horizontal")`.

> [Mantine docs — ActionIcon](https://mantine.dev/core/action-icon/)

## CloseButton

X-icon button for closing modals, dismissing alerts, removing tags, etc.

```python
mn.close_button(
    on_click=State.dismiss,
    size="md",
    radius="xl",
    icon_size=16,
    aria_label="Close",
)
```

Props: `size`, `radius`, `icon`, `icon_size`, `color`, `gradient`, `auto_contrast`,
`disabled`, `data_disabled`, `loading`, `aria_label`, `on_click`, `variant`
(`"subtle"` | `"transparent"`).

> [Mantine docs — CloseButton](https://mantine.dev/core/close-button/)

## UnstyledButton

Button element with no default styling — use when wrapping arbitrary clickable content.

```python
mn.unstyled_button(
    mn.group(
        mn.avatar(src=State.user.avatar),
        mn.text(State.user.name),
    ),
    on_click=State.open_profile,
)
```

No component-specific props beyond `MantineButtonBase` (href, target, type,
loading, loader_props, disabled, etc.).

> [Mantine docs — UnstyledButton](https://mantine.dev/core/unstyled-button/)

## Tooltip

```python
mn.tooltip(
    mn.button("Hover me"),
    label="Tooltip text",
    position="top",
    with_arrow=True,
    open_delay=200,
)
```

Props: `label`, `position`, `offset`, `open_delay`, `close_delay`, `color`,
`radius`, `with_arrow`, `multiline`, `opened` (controlled),
`interactive` (keeps the tooltip open while the pointer moves
from the target onto the tooltip content; use when the label contains links
or other interactive elements), `hide_detached` (default `True`: hides when the
target is removed, hidden or scrolled out of a clipping container). An open
tooltip keeps its position instead of flipping while visible.

Floating tooltip: `mn.tooltip.floating(child, label="Follows cursor")`.

> [Mantine docs — Tooltip](https://mantine.dev/core/tooltip/)

## HoverCard

Reveals a card when hovering over a trigger element.

```python
mn.hover_card(
    mn.hover_card.target(
        mn.avatar(src="/img/user.jpg", radius="xl"),
    ),
    mn.hover_card.dropdown(
        mn.stack(
            mn.group(
                mn.avatar(src="/img/user.jpg"),
                mn.stack(
                    mn.text("Alice Smith", fw=500),
                    mn.text("@alice", size="xs", c="dimmed"),
                    gap=2,
                ),
            ),
            mn.text("Full stack developer at Acme Corp.", size="sm"),
            gap="xs",
        ),
    ),
    width=280,
    shadow="md",
    open_delay=200,
    close_delay=150,
)
```

Sub-components: `mn.hover_card.target(child)`, `mn.hover_card.dropdown(*content)`.

Opens on hover and on keyboard focus, closes on Escape or an outside press, and
does not open on tap. To open on tap instead of focus:
`events={"focus": False, "touch": True}, close_on_escape=False`.

Props: `position`, `offset`, `with_arrow`, `transition_props`, `width`, `shadow`,
`open_delay`, `close_delay`, `initially_opened`, `keep_mounted`, `disabled`,
`events`, `interactive`, `role`, `return_focus`, `close_on_escape`, `on_open`,
`on_close`, `on_dismiss`.

> [Mantine docs — HoverCard](https://mantine.dev/core/hover-card/)

## DataList

Semantic label/value pairs rendered as `dl`/`dt`/`dd`.

```python
mn.data_list(
    mn.data_list.item(
        mn.data_list.item_label("Name"),
        mn.data_list.item_value("Jane Doe"),
    ),
    mn.data_list.item(
        mn.data_list.item_label("Email"),
        mn.data_list.item_value("jane@example.com"),
    ),
    orientation="horizontal",  # or "vertical"
    with_divider=True,
    label_width=120,
)
```

Props: `gap`, `label_width`, `orientation` (`"horizontal"|"vertical"`), `size`,
`with_divider`. Sub-components: `mn.data_list.item`, `mn.data_list.item_label`
(`dt`), `mn.data_list.item_value` (`dd`).

> [Mantine docs — DataList](https://mantine.dev/core/data-list/)

## EmptyState

Placeholder for "no data" situations, with optional call-to-action.

```python
# Shorthand props
mn.empty_state(
    icon=rx.icon("search-x", size=32),
    title="No results found",
    description="Try adjusting your filters.",
    with_indicator_background=True,
    variant="light",
    align="center",
)

# Compound sub-components (for an action button)
mn.empty_state(
    mn.empty_state.indicator(rx.icon("inbox", size=32)),
    mn.empty_state.title("Inbox empty"),
    mn.empty_state.description("New messages appear here."),
    mn.empty_state.actions(mn.button("Refresh", variant="light")),
)
```

Props: `align` (`"center"|"left"|"right"`), `color`, `description`, `icon`,
`size`, `title`, `with_indicator_background`, `variant` (`"filled"|"light"`).
Sub-components: `indicator`, `title`, `description`, `actions`.

> [Mantine docs — EmptyState](https://mantine.dev/core/empty-state/)

## Persona

Avatar, presence badge and up to four text lines.

```python
mn.persona(
    name="Jane Fisher",
    secondary_text="Product designer",
    tertiary_text="Berlin",
    avatar={"src": "/jane.png"},  # Avatar props, or a component
    presence="available",  # or {"status": "away", "outOfOffice": True}
    size="lg",
    text_position="after",  # after | before | below
)
```

Presence statuses: `available`, `away`, `busy`, `do-not-disturb`, `offline`,
`out-of-office`, `blocked`, `unknown`, `none`. Also `quaternary_text`,
`labels` (accessible status labels), `presence_only`, `text_alignment`,
`radius`. Custom layouts: `mn.persona.avatar`, `mn.persona.presence`,
`mn.persona.text(level=1..4)`.

> [Mantine docs — Persona](https://mantine.dev/core/persona/)

## Stat

Key metric with label, formatted value, trend and loading state.

```python
mn.stat(
    label="Revenue",
    value=45231.89,
    prefix="$",
    thousand_separator=",",
    decimal_scale=2,
    fixed_decimal_scale=True,
    diff=12.5,  # positive = up indicator, negative = down
    animate=True,  # RollingNumber on value changes
    loading=State.loading,
)
mn.stat.countdown(
    label="Ends in",
    value=1_893_456_000_000,  # epoch ms
    format="D [d] HH:mm:ss",
    on_finish=State.expire,
)
```

Also `suffix`, `decimal_separator`, `icon`, `color`, `size`, `with_diff_icon`,
`diff_labels`, `animation_duration`, JS `formatter`/`diff_formatter`.
Countdown fires `on_tick(remaining_ms)`; keep `value` stable, a new target
restarts it. Sub-components: `mn.stat.label`, `.value`, `.diff`, `.icon`.

> [Mantine docs — Stat](https://mantine.dev/core/stat/)

## QRCode

SVG QR code, no extra dependency.

```python
mn.qr_code(
    value="https://example.com",
    size=160,
    color="blue",
    error_correction_level="H",  # L | M | Q | H; use H with a logo
    logo=mn.theme_icon(rx.icon("zap"), radius="xl"),
)
```

> [Mantine docs — QRCode](https://mantine.dev/core/qr-code/)
