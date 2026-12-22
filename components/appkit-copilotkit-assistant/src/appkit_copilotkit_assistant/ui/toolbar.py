"""Controls below the composer: web search, tools, skills and model."""

from typing import Any

import reflex as rx

import appkit_mantine as mn
from appkit_assistant.roles import ASSISTANT_WEB_SEARCH_ROLE
from appkit_copilotkit_assistant.state.chat import ChatState
from appkit_copilotkit_assistant.state.prompts import PromptPaletteState
from appkit_copilotkit_assistant.state.selection import ChatSelectionState, ToolOption
from appkit_user.authentication.components import requires_role


def _icon_button(icon: str, label: str, on_click: Any, **props: Any) -> rx.Component:
    return mn.tooltip(
        mn.action_icon(
            rx.icon(icon, size=16),
            on_click=on_click,
            aria_label=label,
            size="md",
            **{"variant": "subtle", **props},
        ),
        label=label,
    )


def _model_picker() -> rx.Component:
    return mn.combobox_popover(
        mn.combobox_popover.target(
            mn.button(
                rx.cond(
                    ChatSelectionState.model_id != "",
                    ChatSelectionState.model.label,
                    "Wähle ein Modell",
                ),
                right_section=rx.icon("chevrons-up-down", size=14),
                variant="subtle",
                size="compact-sm",
                fw=400,
                maw="50%",
                aria_label="Modell wählen",
                loading=~ChatSelectionState.can_send,
            )
        ),
        data=ChatSelectionState.model_options,
        value=ChatSelectionState.model_id,
        on_change=ChatSelectionState.select_model,
        searchable=True,
        allow_deselect=False,
        nothing_found_message="Keine Modelle gefunden",
        custom_attrs={"classNames": {"search": "appkit-model-search"}},
        combobox_props={
            "position": "top-end",
            "width": 260,
            "shadow": "md",
        },
    )


def _web_search() -> rx.Component:
    is_on = ChatSelectionState.web_search
    return requires_role(
        rx.cond(
            ChatSelectionState.model.supports_search,
            _icon_button(
                "globe",
                "Websuche",
                ChatSelectionState.toggle_web_search,
                variant=rx.cond(is_on, "light", "subtle"),
                aria_pressed=is_on,
            ),
        ),
        role=ASSISTANT_WEB_SEARCH_ROLE.name,
    )


def _option(option: ToolOption, selected: rx.Var, on_change: Any) -> rx.Component:
    return mn.switch(
        label=option.name,
        description=option.description,
        checked=selected.contains(option.id),
        on_change=lambda checked: on_change(option.id, checked),
        mb="sm",
    )


def _options(
    options: rx.Var, selected: rx.Var, on_change: Any, intro: str, empty: str
) -> rx.Component:
    return rx.cond(
        options.length() > 0,
        mn.stack(
            mn.text(intro, size="sm", c="dimmed"),
            mn.scroll_area.autosize(
                rx.foreach(options, lambda o: _option(o, selected, on_change)),
                mah="50vh",
                scrollbars="y",
                type="auto",
                offset_scrollbars=True,
            ),
            gap="md",
        ),
        mn.text(empty, size="sm", c="dimmed"),
    )


def _servers() -> rx.Component:
    return _options(
        ChatSelectionState.servers,
        ChatSelectionState.server_ids,
        ChatSelectionState.toggle_server,
        "Wähle deine Werkzeuge für diese Unterhaltung aus.",
        "Es sind derzeit keine Werkzeuge verfügbar.",
    )


def _skills() -> rx.Component:
    return _options(
        ChatSelectionState.skills,
        ChatSelectionState.skill_ids,
        ChatSelectionState.toggle_skill,
        "Wähle deine Fähigkeiten für diese Unterhaltung aus.",
        "Es sind derzeit keine Fähigkeiten verfügbar.",
    )


def _count(icon: str, selected: rx.Var, options: rx.Var) -> rx.Component:
    return mn.group(
        rx.icon(icon, size=14),
        mn.text(f"{selected.length()} / {options.length()}", size="xs"),
        gap="4px",
        wrap="nowrap",
    )


def _tools() -> rx.Component:
    model = ChatSelectionState.model
    both = model.supports_tools & model.supports_skills
    return rx.cond(
        model.supports_tools | model.supports_skills,
        mn.popover(
            mn.popover.target(
                mn.button(
                    mn.group(
                        rx.cond(
                            model.supports_tools,
                            _count(
                                "pencil-ruler",
                                ChatSelectionState.server_ids,
                                ChatSelectionState.servers,
                            ),
                        ),
                        rx.cond(
                            model.supports_skills,
                            _count(
                                "sparkles",
                                ChatSelectionState.skill_ids,
                                ChatSelectionState.skills,
                            ),
                        ),
                        gap="sm",
                        wrap="nowrap",
                    ),
                    variant="subtle",
                    size="compact-sm",
                    aria_label="Werkzeuge verwalten",
                )
            ),
            mn.popover.dropdown(
                rx.cond(
                    both,
                    mn.segmented_control(
                        data=[
                            {"value": "tools", "label": "Werkzeuge"},
                            {"value": "skills", "label": "Skills"},
                        ],
                        value=ChatSelectionState.tools_tab,
                        on_change=ChatSelectionState.set_tools_tab,
                        full_width=True,
                        mb="md",
                    ),
                ),
                rx.cond(
                    model.supports_tools
                    & (~both | (ChatSelectionState.tools_tab == "tools")),
                    _servers(),
                    _skills(),
                ),
                mn.button(
                    "Alle abwählen",
                    on_click=ChatSelectionState.clear_tools,
                    left_section=rx.icon("paintbrush", size=14),
                    variant="subtle",
                    size="xs",
                    mt="md",
                ),
            ),
            position="top-start",
            width=420,
            shadow="md",
            with_arrow=True,
        ),
    )


@rx.memo
def chat_toolbar() -> rx.Component:
    """A memo, so a choice re-renders only the toolbar, not the chat."""
    return mn.group(
        mn.group(
            _web_search(),
            _tools(),
            _icon_button("paintbrush", "Chatverlauf löschen", ChatState.clear_thread),
            rx.cond(PromptPaletteState.inserting, mn.loader(size="xs")),
            gap="4px",
            wrap="nowrap",
        ),
        _model_picker(),
        justify="space-between",
        gap="xs",
        p="4px 6px 0",
    )
