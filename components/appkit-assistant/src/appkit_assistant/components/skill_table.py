"""Table component for displaying and managing skills."""

import reflex as rx

import appkit_mantine as mn
from appkit_assistant.backend.services.skill_availability import SkillRow
from appkit_assistant.components.skill_dialogs import (
    create_skill_modal,
    delete_skill_dialog,
)
from appkit_assistant.state.skill_admin_state import SkillAdminState


def _nowrap_cell(*children: rx.Component) -> rx.Component:
    return mn.table.td(*children, width="1%", style={"whiteSpace": "nowrap"})


def _skill_table_row(skill: SkillRow) -> rx.Component:
    """Render a single skill row."""
    return mn.table.tr(
        mn.table.td(
            mn.group(
                mn.text(
                    skill.name, size="sm", fw="500", style={"whiteSpace": "nowrap"}
                ),
                rx.cond(
                    SkillAdminState.updating_skill_name == skill.name,
                    rx.spinner(size="1"),
                ),
                align="center",
                gap="xs",
                wrap="nowrap",
            ),
            min_width="200px",
        ),
        mn.table.td(
            mn.text(
                skill.description,
                size="sm",
                c="dimmed",
                line_clamp=2,
                title=skill.description,
            ),
        ),
        rx.foreach(
            SkillAdminState.model_columns,
            lambda model: _nowrap_cell(
                mn.checkbox(
                    checked=skill.model_ids.contains(model["value"]),
                    on_change=lambda checked: SkillAdminState.set_skill_model(
                        skill.name, model["value"], checked
                    ),
                    disabled=SkillAdminState.updating_skill_name == skill.name,
                    size="sm",
                    aria_label=model["label"],
                )
            ),
        ),
        _nowrap_cell(
            mn.select(
                value=skill.required_role,
                data=SkillAdminState.available_roles,
                placeholder="nicht eingeschränkt",
                size="xs",
                clearable=True,
                check_icon_position="right",
                on_change=lambda val: SkillAdminState.update_skill_role(
                    skill.name, val
                ),
                w="160px",
            ),
        ),
        _nowrap_cell(
            mn.switch(
                checked=skill.active,
                on_change=lambda checked: SkillAdminState.toggle_skill_active(
                    skill.name, checked
                ),
                size="sm",
            ),
        ),
        _nowrap_cell(delete_skill_dialog(skill)),
    )


def skills_table(
    role_labels: dict[str, str] | None = None,
    available_roles: list[dict[str, str]] | None = None,
    load_on_mount: bool = False,
) -> rx.Component:
    """Admin table for managing skills.

    Args:
        role_labels: Mapping of role names to display labels.
        available_roles: List of available roles for filtering.
        load_on_mount: If True, load skills on component mount.
            Default is False (lazy load via admin page).
    """
    if role_labels is None:
        role_labels = {}
    if available_roles is None:
        available_roles = []

    return mn.stack(
        rx.flex(
            mn.button(
                "Neuen Skill anlegen",
                left_section=rx.icon("plus", size=16),
                size="sm",
                on_click=SkillAdminState.open_create_modal,
                disabled=~SkillAdminState.has_skill_models,
            ),
            mn.text_input(
                placeholder="Skills filtern...",
                left_section=rx.icon("search", size=16),
                left_section_pointer_events="none",
                value=SkillAdminState.search_filter,
                on_change=SkillAdminState.set_search_filter,
                size="sm",
                w="18rem",
            ),
            rx.spacer(),
            mn.button(
                "Synchronisieren",
                left_section=rx.icon("refresh-cw", size=16),
                size="sm",
                variant="outline",
                on_click=SkillAdminState.sync_skills,
                loading=SkillAdminState.syncing,
                disabled=~SkillAdminState.has_skill_models,
            ),
            width="100%",
            margin_bottom="md",
            gap="12px",
            align="center",
        ),
        create_skill_modal(),
        rx.box(
            mn.loading_overlay(
                visible=SkillAdminState.loading | SkillAdminState.syncing,
                overlayProps={"min_height": "200px"},
            ),
            mn.table(
                mn.table.thead(
                    mn.table.tr(
                        mn.table.th(mn.text("Name", size="sm", fw="700")),
                        mn.table.th(mn.text("Beschreibung", size="sm", fw="700")),
                        rx.foreach(
                            SkillAdminState.model_columns,
                            lambda model: mn.table.th(
                                mn.text(model["label"], size="sm", fw="700"),
                                style={"whiteSpace": "nowrap"},
                            ),
                        ),
                        mn.table.th(mn.text("Rolle", size="sm", fw="700")),
                        mn.table.th(mn.text("Aktiv", size="sm", fw="700")),
                        mn.table.th(mn.text("", size="sm")),
                        style=mn.sticky_header_style,
                    ),
                ),
                mn.table.tbody(
                    rx.foreach(
                        SkillAdminState.filtered_skills,
                        _skill_table_row,
                    )
                ),
                sticky_header=True,
                sticky_header_offset="0px",
                striped=False,
                highlight_on_hover=True,
                highlight_on_hover_color=rx.color_mode_cond(
                    light="gray.0",
                    dark="dark.8",
                ),
                w="100%",
            ),
            position="relative",
            w="100%",
            min_height="200px",
        ),
        w="100%",
        on_mount=(
            lambda: (
                [
                    SkillAdminState.set_available_roles(available_roles, role_labels),
                    SkillAdminState.load_skill_models() if load_on_mount else None,
                    SkillAdminState.load_skills_with_toast() if load_on_mount else None,
                ]
                if load_on_mount
                else [SkillAdminState.set_available_roles(available_roles, role_labels)]
            )
        ),
    )
