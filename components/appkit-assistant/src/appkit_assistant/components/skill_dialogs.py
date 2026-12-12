"""Dialog components for skill management."""

import reflex as rx

import appkit_mantine as mn
from appkit_assistant.backend.services.skill_availability import SkillRow
from appkit_assistant.state.skill_admin_state import SkillAdminState

UPLOAD_ID = "skill_zip_upload"


def _upload_model_checkbox(model: rx.Var[dict[str, str]]) -> rx.Component:
    return mn.checkbox(
        label=model["label"],
        checked=SkillAdminState.upload_model_ids.contains(model["value"]),
        on_change=lambda checked: SkillAdminState.toggle_upload_model(
            model["value"], checked
        ),
        size="sm",
    )


def create_skill_modal() -> rx.Component:
    """Modal for uploading a new skill zip file."""
    return mn.modal(
        mn.stack(
            rx.upload(
                rx.cond(
                    rx.selected_files(UPLOAD_ID),
                    mn.stack(
                        mn.text(
                            rx.selected_files(UPLOAD_ID)[0],
                            size="sm",
                            fw="500",
                        ),
                        mn.text(
                            "Klicken zum Ändern",
                            size="xs",
                            c="dimmed",
                        ),
                        align="center",
                        gap="xs",
                    ),
                    mn.stack(
                        mn.text(
                            "ZIP-Datei hierher ziehen oder klicken",
                            size="sm",
                        ),
                        mn.text(
                            "Nur .zip Dateien",
                            size="xs",
                            c="dimmed",
                        ),
                        align="center",
                        gap="xs",
                    ),
                ),
                id=UPLOAD_ID,
                accept={
                    "application/zip": [".zip"],
                    "application/x-zip-compressed": [".zip"],
                },
                max_files=1,
                border="1px dashed var(--mantine-color-gray-5)",
                border_radius="var(--mantine-radius-md)",
                padding="2em",
                width="100%",
                cursor="pointer",
            ),
            mn.stack(
                mn.text("Verfügbar für", size="sm", fw="500"),
                rx.foreach(SkillAdminState.model_columns, _upload_model_checkbox),
                gap="xs",
            ),
            mn.group(
                mn.button(
                    "Abbrechen",
                    variant="subtle",
                    on_click=SkillAdminState.close_create_modal,
                ),
                mn.button(
                    "Hochladen",
                    on_click=SkillAdminState.handle_upload(
                        rx.upload_files(upload_id=UPLOAD_ID)
                    ),
                    loading=SkillAdminState.uploading,
                    disabled=~rx.selected_files(UPLOAD_ID).bool()
                    | (SkillAdminState.upload_model_ids.length() == 0),
                ),
                w="100%",
                gap="9px",
                mt="12px",
                justify="flex-end",
            ),
            gap="12px",
            w="100%",
        ),
        title="Neuen Skill anlegen",
        opened=SkillAdminState.create_modal_open,
        on_close=SkillAdminState.close_create_modal,
        size="md",
        centered=True,
        overlay_props={"backgroundOpacity": 0.5, "blur": 4},
    )


def delete_skill_dialog(skill: SkillRow) -> rx.Component:
    """Delete confirmation dialog for a skill."""
    return mn.delete_dialog(
        title="Skill löschen",
        content=skill.name,
        on_click=lambda: SkillAdminState.delete_skill(skill.name),
        icon_button=True,
        variant="subtle",
        color="red",
    )
