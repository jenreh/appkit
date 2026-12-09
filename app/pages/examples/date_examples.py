"""Date component examples."""

from __future__ import annotations

import reflex as rx

import appkit_mantine as mn

from app.components.examples import example_box
from app.components.navbar import app_navbar
from app.components.templates import navbar_layout


class DateExampleState(rx.State):
    """State for date examples."""

    date_value: str = ""
    datetime_value: str = ""
    inline_datetime_value: str = ""

    def set_date_value(self, val: str) -> None:
        """Set date value."""
        self.date_value = val

    def set_datetime_value(self, val: str) -> None:
        """Set datetime value."""
        self.datetime_value = val

    def set_inline_datetime_value(self, val: str) -> None:
        """Set inline date time value."""
        self.inline_datetime_value = val

    masked_date: str = ""
    quarter: str = ""
    week: str = ""
    week_range: list[str | None] = []

    @rx.event
    def set_masked_date(self, val: str) -> None:
        self.masked_date = val

    @rx.event
    def set_quarter(self, val: str) -> None:
        self.quarter = val

    @rx.event
    def set_week(self, val: str) -> None:
        self.week = val

    @rx.event
    def set_week_range(self, val: list[str | None]) -> None:
        self.week_range = val


def _period_pickers() -> rx.Component:
    return mn.simple_grid(
        example_box(
            "MaskedDateInput",
            mn.masked_date_input(
                label="Appointment",
                fields_order=["day", "month", "year"],
                date_separator=".",
                with_time=True,
                with_dropdown=True,
                clearable=True,
                on_change=DateExampleState.set_masked_date,
            ),
            state_value=DateExampleState.masked_date,
        ),
        example_box(
            "QuarterPickerInput",
            mn.quarter_picker_input(
                label="Reporting quarter",
                placeholder="Pick quarter",
                value=DateExampleState.quarter,
                on_change=DateExampleState.set_quarter,
            ),
            state_value=DateExampleState.quarter,
        ),
        example_box(
            "WeekPickerInput",
            mn.week_picker_input(
                label="Sprint week",
                placeholder="Pick week",
                first_day_of_week=1,
                value=DateExampleState.week,
                on_change=DateExampleState.set_week,
            ),
            state_value=DateExampleState.week,
        ),
        example_box(
            "QuarterPicker (inline)",
            mn.center(mn.quarter_picker(type="multiple")),
        ),
        example_box(
            "WeekPicker (range)",
            mn.center(
                mn.week_picker(
                    type="range",
                    value=DateExampleState.week_range,
                    on_change=DateExampleState.set_week_range,
                )
            ),
            state_value=DateExampleState.week_range.join(" to "),
        ),
        cols=2,
        spacing="md",
    )


@navbar_layout(
    route="/examples/date",
    title="Date Examples",
    description="Mantine Date Components",
    navbar=app_navbar(),
    with_header=False,
)
def date_examples_page() -> rx.Component:
    """Date examples page."""
    return mn.container(
        mn.stack(
            mn.title("Dates & Time", order=1),
            mn.text(
                "Components for capturing date and time input.",
                size="md",
                c="dimmed",
            ),
            # Inputs Section
            mn.title("Inputs", order=2, mt="lg"),
            mn.text(
                "Input components with dropdowns or modals.", size="sm", c="dimmed"
            ),
            mn.simple_grid(
                example_box(
                    "DateInput (Basic)",
                    mn.date_input(
                        label="Date Input",
                        placeholder="Pick a date",
                        value=DateExampleState.date_value,
                        on_change=DateExampleState.set_date_value,
                        clearable=True,
                    ),
                    state_value=DateExampleState.date_value,
                ),
                example_box(
                    "DatePickerInput (Popover)",
                    mn.date_picker_input(
                        label="Date Picker",
                        placeholder="Pick date",
                        clearable=True,
                    ),
                ),
                example_box(
                    "DatePickerInput (Range)",
                    mn.date_picker_input(
                        label="Date Range",
                        placeholder="Pick range",
                        type="range",
                        clearable=True,
                    ),
                ),
                example_box(
                    "DatePickerInput (Native Level Select)",
                    mn.date_picker_input(
                        label="Date Picker",
                        placeholder="Pick date",
                        with_native_level_select=True,
                        clearable=True,
                    ),
                ),
                example_box(
                    "DateTimePicker",
                    mn.date_time_picker(
                        label="Date & Time",
                        placeholder="Pick date and time",
                        value=DateExampleState.datetime_value,
                        on_change=DateExampleState.set_datetime_value,
                        clearable=True,
                    ),
                    state_value=DateExampleState.datetime_value,
                ),
                example_box(
                    "MonthPickerInput with Presets",
                    mn.month_picker_input(
                        label="Pick Month",
                        placeholder="Pick a month",
                        presets=[
                            {"label": "January", "value": "2024-01-01"},
                            {"label": "December", "value": "2024-12-01"},
                        ],
                    ),
                ),
                example_box(
                    "MonthPickerInput",
                    mn.month_picker_input(
                        label="Pick Month",
                        placeholder="Pick a month",
                    ),
                ),
                example_box(
                    "YearPickerInput",
                    mn.year_picker_input(
                        label="Pick Year",
                        placeholder="Pick a year",
                    ),
                ),
                example_box(
                    "TimeInput",
                    mn.time_input(
                        label="Time Input",
                        with_seconds=True,
                    ),
                ),
                cols=2,
                spacing="md",
            ),
            # Inline Pickers Section
            mn.title("Inline Pickers", order=2, mt="lg"),
            mn.text(
                "Calendar components rendered directly in the page.",
                size="sm",
                c="dimmed",
            ),
            mn.simple_grid(
                example_box(
                    "Calendar",
                    mn.center(mn.calendar()),
                ),
                example_box(
                    "DatePicker (Range)",
                    mn.center(
                        mn.date_picker(
                            number_of_columns=1,
                            type="range",
                        )
                    ),
                ),
                example_box(
                    "DatePicker (Native Level Select)",
                    mn.center(
                        mn.date_picker(
                            with_native_level_select=True,
                        )
                    ),
                ),
                example_box(
                    "MonthPicker",
                    mn.center(mn.month_picker()),
                ),
                example_box(
                    "YearPicker",
                    mn.center(mn.year_picker()),
                ),
                example_box(
                    "TimeGrid",
                    mn.center(
                        mn.time_grid(
                            data=["09:00", "10:00", "11:00", "12:00"],
                        )
                    ),
                ),
                example_box(
                    "InlineDateTimePicker",
                    mn.center(
                        mn.inline_date_time_picker(
                            value=DateExampleState.inline_datetime_value,
                            on_change=DateExampleState.set_inline_datetime_value,
                            with_seconds=True,
                            value_format="DD.MM.YYYY HH:mm:ss",
                        )
                    ),
                    state_value=DateExampleState.inline_datetime_value,
                ),
                cols=2,
                spacing="md",
            ),
            mn.title("Masked, Quarter & Week Pickers", order=2, mt="lg"),
            _period_pickers(),
            spacing="md",
            w="100%",
            mb="6rem",
        ),
        size="lg",
        w="100%",
    )
