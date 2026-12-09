# Inputs — Specialized

## Contents

- Slider, RangeSlider
- FileInput
- PinInput
- Rating
- ColorInput
- ColorPicker
- HueSlider / AlphaSlider
- AngleSlider
- ColorWheel
- PhoneInput
- Mentions
- Emoji pickers (`@mantine/emoji`)

## Slider and RangeSlider

```python
mn.slider(
    default_value=50,
    min=0,
    max=100,
    step=1,
    start_point_value=0,  # value where the filled track starts
    marks=[
        {"value": 0, "label": "0%"},
        {"value": 50, "label": "50%"},
        {"value": 100, "label": "100%"},
    ],
    on_change=State.set_volume,
    on_change_end=State.commit_volume,  # fires only on mouse release
)

mn.range_slider(
    default_value=[20, 80],  # list[int | float]
    min=0,
    max=1000,
    min_range=10,  # minimum gap between the two thumbs
    on_change=State.set_price_range,
)
```

**on_change receives numeric value directly** (or `list` for RangeSlider).

Common props: `min`, `max`, `step`, `large_step` (Shift+Arrow / PageUp / PageDown,
default `10 * step`), `label`, `label_always_on`, `marks`,
`restrict_to_marks`, `start_point_value`, `color`, `size`, `radius`, `disabled`,
`inverted`, `on_change_end`.

RangeSlider-specific: `min_range`, `max_range`.

> [Mantine docs — Slider](https://mantine.dev/core/slider/)

## FileInput

Button-style file picker. Use `mn.dropzone` (extensions.md) for drag-and-drop.

```python
mn.file_input(
    label="Upload document",
    placeholder="Click to select file",
    accept="image/png,image/jpeg",  # MIME types
    multiple=False,
    clearable=True,
    on_change=State.handle_file,  # receives the browser File (or list when multiple)
)
```

`on_change` hands over the browser `File` object, not an upload. To store file
content on the server, use Reflex's upload flow (`rx.upload` + `rx.upload_files`).

Props: `accept`, `multiple`, `capture`, `clearable`, `value_component`, plus the
input base props (`label`, `description`, `error`, `placeholder`, `required`,
`disabled`, `radius`, `size`, `left_section`, `right_section`, `with_asterisk`,
`name`, `on_change`).

> [Mantine docs — FileInput](https://mantine.dev/core/file-input/)

## PinInput

Multi-character PIN / OTP code entry.

```python
mn.pin_input(
    length=6,
    type="number",  # "number" | "alphanumeric" | regex
    placeholder="·",
    mask=True,  # hides characters like password
    one_time_code=True,  # autocomplete="one-time-code" for SMS OTP
    value=State.otp,
    on_change=State.set_otp,  # receives str on each change
    on_complete=State.verify_otp,  # receives str when all chars filled
)
```

Props: `length`, `type` (`"number"`, `"alphanumeric"`, or regex), `mask`,
`one_time_code`, `placeholder`, `value`, `default_value`, `name`, `auto_focus`,
`disabled`, `read_only`, `error`, `input_mode`, `input_type`, `size`, `radius`,
`manage_focus`, `on_change`, `on_complete` (both receive `str`).

> [Mantine docs — PinInput](https://mantine.dev/core/pin-input/)

## Rating

Star rating input.

```python
mn.rating(
    value=State.rating,
    on_change=State.set_rating,  # receives float
    count=5,
    fractions=2,  # half-stars
    size="lg",
    color="yellow",
    read_only=False,
    highlight_selected_only=False,
)
```

Props: `value`, `default_value`, `count`, `fractions` (segments per item, e.g. 2 = half),
`size`, `color`, `read_only`, `allow_clear`, `highlight_selected_only`,
`empty_symbol`, `full_symbol`, `name`, `on_change`, `on_hover` (receives `float`;
`-1` when the pointer leaves).

> [Mantine docs — Rating](https://mantine.dev/core/rating/)

## ColorInput

Text input + swatch + popover color picker.

```python
mn.color_input(
    label="Brand color",
    value=State.color,
    on_change=State.set_color,  # receives str (hex/rgba)
    on_change_end=State.persist_color,  # receives str when commit
    format="hex",  # "hex" | "rgba" | "hsla" | "hsl" | "rgb"
    swatches=["#fa5252", "#fd7e14", "#fab005", "#2f9e44", "#1971c2"],
    disallow_input=False,
    with_eye_dropper=True,
    with_picker=True,
    fix_on_blur=True,
    close_on_color_swatch_click=False,
    full_width=False,  # True: dropdown picker matches input width
)
```

Props: `format`, `swatches`, `swatches_per_row`, `disallow_input`, `fix_on_blur`,
`with_eye_dropper`, `with_picker`, `with_preview`, `full_width`,
`popover_props`, `close_on_color_swatch_click`, `eye_dropper_icon`,
`left_section`, `right_section`, `label`, `description`, `error`, `placeholder`,
`size`, `radius`, `disabled`, `required`, `with_asterisk`, `value`, `default_value`,
`on_change`, `on_change_end`.

> [Mantine docs — ColorInput](https://mantine.dev/core/color-input/)

## ColorPicker

Standalone color picker (no input field).

```python
mn.color_picker(
    value=State.color,
    on_change=State.set_color,
    format="hex",
    swatches=["#fa5252", "#fab005", "#1971c2"],
    swatches_per_row=10,
    full_width=False,
    size="md",
)
```

Props: `format`, `swatches`, `swatches_per_row`, `full_width`, `size`, `saturation_label`,
`hue_label`, `alpha_label`, `focusable`, `with_picker`, `value`, `default_value`,
`on_change`, `on_change_end`.

> [Mantine docs — ColorPicker](https://mantine.dev/core/color-picker/)

## HueSlider / AlphaSlider

Standalone slider primitives for building custom color UIs.

```python
mn.hue_slider(
    value=State.hue,
    on_change=State.set_hue,  # receives float (0-360)
    on_change_end=State.commit_hue,
    size="sm",
)

mn.alpha_slider(
    color="#ff0000",
    value=State.alpha,
    on_change=State.set_alpha,  # receives float (0-1)
    size="sm",
)
```

HueSlider props: `value`, `on_change`, `on_change_end`, `size`, `focusable`.

AlphaSlider props: `value`, `color` (base color for transparency preview),
`on_change`, `on_change_end`, `size`, `focusable`.

> [Mantine docs — Color Picker primitives](https://mantine.dev/core/color-picker/)

## AngleSlider

Circular slider for picking an angle (0–360°). Useful for rotation, direction, gradient angle.

```python
mn.angle_slider(
    value=State.angle,
    on_change=State.set_angle,  # receives int (0-360)
    on_change_end=State.commit_angle,
    size=120,
    thumb_size=12,
    marks=[
        {"value": 0, "label": "N"},
        {"value": 90, "label": "E"},
        {"value": 180, "label": "S"},
        {"value": 270, "label": "W"},
    ],
    with_label=True,
    step=1,
)
```

Props: `value`, `default_value`, `size`, `thumb_size`, `step`, `marks`, `with_label`,
`restrict_to_marks`, `disabled`, `aria_label`, `name`, `on_change`, `on_change_end`,
`on_scrub_start`, `on_scrub_end`, `format_label` (JS function, e.g.
`rx.Var("(v) => `${v}°`")`).

> [Mantine docs — AngleSlider](https://mantine.dev/core/angle-slider/)

## ColorWheel

Circular hue selector. The value is a hue from 0 to 360; build the color with
`hsl()`.

```python
mn.color_wheel(
    value=State.hue,
    on_change=State.set_hue,  # receives int 0..360
    size=150,
    thickness=18,
    saturation=80,  # paints the ring, does not change the value
    lightness=55,
    with_thumb_indicator=True,
    aria_label="Hue",
)
mn.color_swatch(color=f"hsl({State.hue}, 80%, 55%)")
```

Props: `value`, `default_value`, `step`, `size`, `thickness`, `thumb_size`,
`saturation`, `lightness`, `with_thumb_indicator`, `disabled`, `name`,
`aria_label`, `on_change`, `on_change_end`, `on_scrub_start`, `on_scrub_end`.

> [Mantine docs — ColorWheel](https://mantine.dev/core/color-wheel/)

## PhoneInput

International phone input with country selector, dial-code auto-detection and
per-country masks.

```python
mn.phone_input(
    label="Phone",
    default_country="de",
    preferred_countries=["de", "at", "ch"],
    searchable=True,
    with_extension=True,  # "+4930123456x12"
    on_change=State.set_phone,  # raw E.164 string
    on_country_change=State.set_country,  # {"name", "iso2", "dialCode", ...}
)
```

Props: `value`, `default_value`, `default_country`, `preferred_countries`,
`only_countries`, `exclude_countries`, `searchable`, `international`,
`with_extension`, `with_country_auto_detect`, `national_prefix_behavior`
(`auto|strip|preserve`), `with_chevron`, `search_placeholder`,
`nothing_found_message`, `max_dropdown_height`, `combobox_props`, JS functions
`render_flag`, `render_country_option`, `resolve_country`, `get_country_label`
(pass `rx.Var("...")`), events `on_dropdown_open`, `on_dropdown_close`.

> [Mantine docs — PhoneInput](https://mantine.dev/core/phone-input/)

## Mentions

Textarea with a suggestions dropdown after a trigger. Each source is a
`mn.mentions.mention` child. The value stores mentions as `@[Display](id)`.

```python
mn.mentions(
    mn.mentions.mention(trigger="@", data=[{"id": "ann", "display": "Ann"}]),
    mn.mentions.mention(trigger="#", data=State.topics),
    label="Comment",
    value=State.comment,
    on_change=State.set_comment,  # receives the markup string
    min_rows=3,
)
```

Mentions props: `value`, `default_value`, `single_line`, `min_rows`,
`max_rows`, `anchor_mode` (`caret|left`), `suggestions_placement`,
`suggestions_display` (`overlay|inline`), `mode` (`static` = read-only
highlighted text), `nothing_found_message`, `max_dropdown_height`,
`combobox_props`, `filter`/`render_mention` (JS), `on_selection_change`.
Mention props: `trigger`, `data` (list or JS async function), `markup`,
`with_trigger`, `max_suggestions`, `debounce_ms`, `allow_space_in_query`,
`append_space_on_add`, `on_add({id, display, startPos, endPos})`.

Mantine finds the sources by element type, so `Mentions` is memoized as one
unit; always pass `mn.mentions.mention(...)` as direct children (no
`rx.foreach`/`rx.cond` around them).

> [Mantine docs — Mentions](https://mantine.dev/core/mentions/)

## Emoji pickers (`@mantine/emoji`)

The wrappers load the `@emoji-mart/data` set automatically; pass `data` only
for a custom `{categories, emojis}` set.

```python
mn.emoji_picker(on_emoji_select=State.pick, columns=9)  # dict, char in "emoji"
mn.emoji_picker_input(
    label="Status", clearable=True, value=State.emoji, on_change=State.set_emoji
)  # char or ""
mn.emoji_picker_popover(mn.button("React"), on_emoji_select=State.pick)
```

Picker props: `columns`, `emoji_size`, `with_search`, `with_category_nav`,
`with_preview`, `with_skin_tone_selector`, `skin_tone`, `default_skin_tone`,
`search_placeholder`, `with_unsupported_detection`, `category_labels`,
`labels`, `size`, `on_skin_tone_change`, `on_search_change`. Popover and
input add `opened`, `default_opened`, `close_on_select`, `popover_props`,
`on_opened_change`; the input also takes `picker_props` (camelCase keys).

> [Mantine docs — EmojiPicker](https://mantine.dev/x/emoji-picker/)
