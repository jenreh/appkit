"""Tests for the Mantine 9.8 / 9.9 upgrade — new components and props.

Reflex turns undeclared keyword props into CSS, so every prop checked here
must reach the JSX under its camelCase name and never end up in ``css``.
"""

from __future__ import annotations

import json

import pytest
import reflex as rx

import appkit_mantine as mn
from appkit_mantine.base import MANTINE_VERSION
from appkit_mantine.emoji import EMOJI_LIBRARY, EMOJI_MART_DATA_LIBRARY
from appkit_mantine.inputs_mentions import Mentions


class _State(rx.State):
    value: str = ""
    hue: int = 200

    @rx.event
    def set_value(self, value: str) -> None:
        self.value = value

    @rx.event
    def set_hue(self, value: int) -> None:
        self.hue = value

    @rx.event
    def pick(self, emoji: dict) -> None:
        self.value = emoji.get("emoji", "")


def _rendered(component: rx.Component) -> dict[str, str]:
    props = component.render().get("props", [])
    return dict(p.split(":", 1) if ":" in p else (p, "") for p in props)


def _tag(component: rx.Component) -> str:
    return component.render().get("name", "")


def _assert_props(component: rx.Component, *names: str) -> dict[str, str]:
    props = _rendered(component)
    missing = set(names) - set(props)
    assert not missing, f"missing {missing} in {sorted(props)}"
    css = props.get("css", "")
    for name in names:
        assert name not in css, f"{name} leaked into css: {css}"
    return props


def test_version_pin() -> None:
    assert MANTINE_VERSION == "9.9.0"


# ---------------------------------------------------------------------------
# New @mantine/core components
# ---------------------------------------------------------------------------


def test_color_wheel() -> None:
    comp = mn.color_wheel(
        value=_State.hue,
        on_change=_State.set_hue,
        size=160,
        thickness=16,
        saturation=80,
        lightness=50,
        with_thumb_indicator=True,
        aria_label="Hue",
    )
    assert comp.library == f"@mantine/core@{MANTINE_VERSION}"
    assert _tag(comp) == "ColorWheel"
    props = _assert_props(
        comp, "thickness", "saturation", "lightness", "withThumbIndicator", "onChange"
    )
    assert '"aria-label"' in props
    assert {"on_change_end", "on_scrub_start", "on_scrub_end"} <= set(
        comp.get_event_triggers()
    )


def test_compare_slider() -> None:
    comp = mn.compare_slider(
        before=mn.image(src="a.png"),
        after=mn.image(src="b.png"),
        orientation="vertical",
        default_position=30,
        change_position_on_hover=True,
        keyboard_step=10,
        aria_label="Compare",
        h=200,
    )
    assert _tag(comp) == "CompareSlider"
    _assert_props(
        comp,
        "before",
        "after",
        "orientation",
        "defaultPosition",
        "changePositionOnHover",
        "keyboardStep",
    )
    assert "on_position_change" in comp.get_event_triggers()


def test_qr_code() -> None:
    comp = mn.qr_code(
        value="https://mantine.dev",
        size=180,
        error_correction_level="H",
        logo=mn.avatar(name="M"),
        margin=2,
    )
    assert _tag(comp) == "QRCode"
    _assert_props(comp, "value", "size", "errorCorrectionLevel", "logo", "margin")


def test_tilt_and_layer() -> None:
    comp = mn.tilt(
        mn.tilt.layer(mn.text("Front"), depth=1, shift=30),
        max_rotate=20,
        with_glare=True,
        track_window=True,
        radius="md",
    )
    assert _tag(comp) == "Tilt"
    _assert_props(comp, "maxRotate", "withGlare", "trackWindow", "radius")
    layer = mn.tilt.layer(depth=0.5, shift=10)
    assert _tag(layer) == "Tilt.Layer"
    _assert_props(layer, "depth", "shift")


def test_persona_tree() -> None:
    comp = mn.persona(
        name="Jane Fisher",
        secondary_text="Designer",
        tertiary_text="Berlin",
        avatar={"src": "jane.png"},
        presence={"status": "away", "outOfOffice": True},
        text_position="below",
        size="lg",
    )
    assert _tag(comp) == "Persona"
    _assert_props(comp, "name", "secondaryText", "tertiaryText", "avatar", "presence")
    assert _tag(mn.persona.presence(presence="busy")) == "Persona.Presence"
    assert _tag(mn.persona.avatar(name="JF")) == "Persona.Avatar"
    assert _tag(mn.persona.text("x", level=2)) == "Persona.Text"


def test_stat_and_countdown() -> None:
    comp = mn.stat(
        label="Revenue",
        value=45231.89,
        prefix="$",
        thousand_separator=",",
        decimal_scale=2,
        fixed_decimal_scale=True,
        diff=12.5,
        animate=True,
        loading=False,
    )
    assert _tag(comp) == "Stat"
    _assert_props(
        comp,
        "label",
        "prefix",
        "thousandSeparator",
        "decimalScale",
        "fixedDecimalScale",
        "diff",
        "animate",
    )
    countdown = mn.stat.countdown(
        value=1_900_000_000_000, format="D [d] HH:mm:ss", on_finish=_State.set_value("")
    )
    assert _tag(countdown) == "Stat.Countdown"
    _assert_props(countdown, "value", "format", "onFinish")
    assert "on_tick" in countdown.get_event_triggers()
    assert _tag(mn.stat.diff(value=-3)) == "Stat.Diff"
    assert _tag(mn.stat.label("x")) == "Stat.Label"


def test_phone_input() -> None:
    comp = mn.phone_input(
        label="Phone",
        default_country="de",
        preferred_countries=["de", "at", "ch"],
        searchable=True,
        with_extension=True,
        on_change=_State.set_value,
    )
    assert _tag(comp) == "PhoneInput"
    _assert_props(
        comp,
        "defaultCountry",
        "preferredCountries",
        "searchable",
        "withExtension",
        "onChange",
    )
    assert {"on_country_change", "on_dropdown_open"} <= set(comp.get_event_triggers())


def test_mentions_with_sources() -> None:
    comp = mn.mentions(
        mn.mentions.mention(trigger="@", data=[{"id": "1", "display": "Ann"}]),
        mn.mentions.mention(trigger="#", data=[{"id": "t", "display": "ui"}]),
        label="Comment",
        value=_State.value,
        on_change=_State.set_value,
        min_rows=3,
    )
    assert _tag(comp) == "Mentions"
    props = _assert_props(comp, "minRows", "onChange", "value")
    assert ".value" in props["onChange"]
    mention = mn.mentions.mention(trigger="@", data=[], max_suggestions=5)
    assert _tag(mention) == "Mentions.Mention"
    _assert_props(mention, "trigger", "data", "maxSuggestions")


def test_mentions_memoized_as_one_unit() -> None:
    # Mantine finds Mention children by element type; a separately memoized
    # child would be ignored, so the subtree must not be split.
    assert Mentions._memoization_mode.recursive is False


def test_download_trigger_wrapper() -> None:
    comp = mn.download_trigger(
        "Export",
        data=_State.value,
        file_name="report.csv",
        mime_type="text/csv",
        variant="light",
    )
    assert comp.library.startswith("$/public/external/")
    assert comp.library.endswith("download_trigger.jsx")
    assert _tag(comp) == "DownloadButton"
    _assert_props(comp, "data", "fileName", "mimeType", "variant")
    assert {"on_download_complete", "on_error"} <= set(comp.get_event_triggers())


# ---------------------------------------------------------------------------
# @mantine/dates
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("factory", "tag"),
    [
        (mn.quarter_picker, "QuarterPicker"),
        (mn.week_picker, "WeekPicker"),
        (mn.quarter_picker_input, "QuarterPickerInput"),
        (mn.week_picker_input, "WeekPickerInput"),
    ],
)
def test_period_pickers(factory, tag: str) -> None:
    comp = factory(type="range", presets=[], on_change=_State.set_value)
    assert comp.library == f"@mantine/dates@{MANTINE_VERSION}"
    assert _tag(comp) == tag
    props = _assert_props(comp, "type", "presets", "onChange")
    assert "?? ''" in props["onChange"]


def test_week_picker_first_day_of_week() -> None:
    _assert_props(mn.week_picker_input(first_day_of_week=0), "firstDayOfWeek")


def test_masked_date_input() -> None:
    comp = mn.masked_date_input(
        label="Birthday",
        fields_order=["day", "month", "year"],
        date_separator=".",
        with_time=True,
        with_dropdown=True,
        on_change=_State.set_value,
    )
    assert comp.library == f"@mantine/dates@{MANTINE_VERSION}"
    assert _tag(comp) == "MaskedDateInput"
    props = _assert_props(
        comp, "fieldsOrder", "dateSeparator", "withTime", "withDropdown", "onChange"
    )
    assert "?? ''" in props["onChange"]


# ---------------------------------------------------------------------------
# @mantine/code-highlight and @mantine/emoji
# ---------------------------------------------------------------------------


def test_diff() -> None:
    comp = mn.diff(
        previous_value="a\nb",
        current_value="a\nc",
        mode="split",
        diff_method="words",
        context_lines=2,
        with_line_numbers=True,
    )
    assert comp.library == f"@mantine/code-highlight@{MANTINE_VERSION}"
    assert _tag(comp) == "Diff"
    _assert_props(
        comp,
        "previousValue",
        "currentValue",
        "mode",
        "diffMethod",
        "contextLines",
        "withLineNumbers",
    )


@pytest.mark.parametrize(
    ("factory", "tag"),
    [
        (mn.emoji_picker, "EmojiPicker"),
        (mn.emoji_picker_popover, "EmojiPickerPopover"),
    ],
)
def test_emoji_pickers(factory, tag: str) -> None:
    comp = factory(columns=8, with_preview=False, on_emoji_select=_State.pick)
    assert comp.library.endswith("emoji_picker.jsx")
    assert _tag(comp) == tag
    _assert_props(comp, "columns", "withPreview", "onEmojiSelect")
    assert EMOJI_LIBRARY in comp.lib_dependencies
    assert EMOJI_MART_DATA_LIBRARY in comp.lib_dependencies


def test_emoji_picker_input() -> None:
    comp = mn.emoji_picker_input(
        label="Reaction", clearable=True, on_change=_State.set_value
    )
    assert _tag(comp) == "EmojiPickerInput"
    props = _assert_props(comp, "clearable", "onChange")
    assert "?? ''" in props["onChange"]
    assert EMOJI_LIBRARY == f"@mantine/emoji@{MANTINE_VERSION}"


# ---------------------------------------------------------------------------
# New props on existing components
# ---------------------------------------------------------------------------


def test_number_input_and_slider_steps() -> None:
    _assert_props(mn.number_input(large_step=100, small_step=0.1), "largeStep")
    _assert_props(mn.number_input(small_step=0.1), "smallStep")
    _assert_props(mn.slider(large_step=20), "largeStep")
    _assert_props(mn.range_slider(large_step=20), "largeStep")


def test_scroll_area_fade() -> None:
    comp = mn.scroll_area(mn.text("x"), scroll_fade="y", scroll_fade_size=40)
    _assert_props(comp, "scrollFade", "scrollFadeSize")


def test_popover_and_menu_click_outside_capture() -> None:
    _assert_props(mn.popover(click_outside_capture=True), "clickOutsideCapture")
    _assert_props(mn.menu(click_outside_capture=True), "clickOutsideCapture")


def test_schedule_slot_label_interval_and_weekend_days() -> None:
    for factory in (mn.schedule.day_view, mn.schedule.week_view):
        _assert_props(factory(events=[], slot_label_interval=120), "slotLabelInterval")
    week = mn.schedule.week_view(
        events=[], business_hours={1: ["09:00", "17:30"], 0: None}
    )
    _assert_props(week, "businessHours")
    _assert_props(
        mn.schedule.mobile_month_view(events=[], with_weekend_days=False),
        "withWeekendDays",
    )


def test_resources_week_view_days_layout() -> None:
    comp = mn.resources_week_view(
        events=[], resources=[], layout="days", day_width=140, with_weekend_days=False
    )
    _assert_props(comp, "layout", "dayWidth", "withWeekendDays")


def test_notifications_auto_close_progress_position() -> None:
    comp = mn.notifications_provider(auto_close_progress_position="top")
    _assert_props(comp, "autoCloseProgressPosition")
    event = mn.notifications.show("Hi", auto_close_progress_position="top")
    assert '"autoCloseProgressPosition": "top"' in json.loads(str(event.args[0][1]))


def test_rich_text_editor_upload_pasted_images() -> None:
    comp = mn.rich_text_editor(upload_pasted_images="all")
    _assert_props(comp, "uploadPastedImages")
