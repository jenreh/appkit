"""State management for skill administration."""

import logging
from collections.abc import AsyncGenerator
from typing import Any

import reflex as rx

from appkit_assistant.backend.database.repositories import ai_model_repo, skill_repo
from appkit_assistant.backend.schemas import AssistantAIModelConfigModel
from appkit_assistant.backend.services.skill_availability import (
    SkillRow,
    build_rows,
    delete_everywhere,
    publish_skill,
    set_availability,
    sync_accounts,
)
from appkit_assistant.backend.services.skill_bundle import SkillBundleError
from appkit_commons.database.session import get_asyncdb_session
from appkit_user.authentication.access import admin_state
from appkit_user.authentication.decorators import requires_admin

logger = logging.getLogger(__name__)

_NO_MODEL_MSG = "Bitte mindestens ein Modell auswählen."


@admin_state
class SkillAdminState(rx.State):
    """State for the admin skill management page."""

    # Data State
    skills: list[SkillRow] = []
    available_roles: list[dict[str, str]] = []
    role_labels: dict[str, str] = {}

    # Skill-capable models. The full records hold API keys: backend only.
    _skill_models: list[AssistantAIModelConfigModel] = []
    model_columns: list[dict[str, str]] = []
    upload_model_ids: list[str] = []

    # UI State
    loading: bool = False
    syncing: bool = False
    search_filter: str = ""
    create_modal_open: bool = False
    uploading: bool = False

    # Name of the skill whose row is being saved
    updating_skill_name: str = ""

    @rx.event
    def set_search_filter(self, value: str) -> None:
        """Set the search filter value."""
        self.search_filter = value

    @rx.var
    def filtered_skills(self) -> list[SkillRow]:
        """Return skills filtered by search_filter (contains in name)."""
        if not self.search_filter:
            return self.skills
        term = self.search_filter.lower()
        return [s for s in self.skills if term in s.name.lower()]

    @rx.var
    def skill_count(self) -> int:
        """Number of skills."""
        return len(self.skills)

    @rx.var
    def has_skills(self) -> bool:
        """Whether any skills exist."""
        return len(self.skills) > 0

    @requires_admin
    async def open_create_modal(self) -> AsyncGenerator[Any, Any]:
        """Open the create skill modal with every model checked."""
        yield rx.clear_selected_files("skill_zip_upload")
        self.upload_model_ids = [m["value"] for m in self.model_columns]
        self.create_modal_open = True

    @rx.event
    def toggle_upload_model(self, model_id: str, checked: bool) -> None:
        """Check or uncheck a model in the upload modal."""
        others = [i for i in self.upload_model_ids if i != model_id]
        self.upload_model_ids = [*others, model_id] if checked else others

    @requires_admin
    async def close_create_modal(self) -> AsyncGenerator[Any, Any]:
        """Close the create skill modal."""
        yield rx.clear_selected_files("skill_zip_upload")
        self.create_modal_open = False

    @rx.event
    def set_available_roles(
        self,
        available_roles: list[dict[str, str]],
        role_labels: dict[str, str],
    ) -> None:
        """Set the available roles for skill access control."""
        self.available_roles = available_roles
        self.role_labels = role_labels

    # ------------------------------------------------------------------
    # Models and skills
    # ------------------------------------------------------------------

    @rx.var
    def has_skill_models(self) -> bool:
        """Whether any skill-capable models exist."""
        return len(self.model_columns) > 0

    @requires_admin
    async def load_skill_models(self) -> None:
        """Load all OpenAI and Google models that support skills."""
        async with get_asyncdb_session() as session:
            models = await ai_model_repo.find_all_skill_capable(session)
            self._skill_models = [
                AssistantAIModelConfigModel.model_validate(m) for m in models
            ]
        self.model_columns = [
            {"value": m.model_id, "label": m.text} for m in self._skill_models
        ]

    @requires_admin
    async def load_skills(self) -> None:
        """Load all skills, merged by name."""
        self.loading = True
        try:
            async with get_asyncdb_session() as session:
                items = await skill_repo.find_all_ordered_by_name(session)
                self.skills = build_rows(items, self._skill_models)
            logger.debug("Loaded %d skills", len(self.skills))
        except Exception as e:
            logger.error("Failed to load skills: %s", e)
            raise
        finally:
            self.loading = False

    @requires_admin
    async def load_skills_with_toast(self) -> AsyncGenerator[Any, Any]:
        """Load skills and show error toast on failure."""
        self.loading = True
        yield
        try:
            await self.load_skills()
        except Exception:
            yield rx.toast.error(
                "Fehler beim Laden der Skills.",
                position="top-right",
            )

    @requires_admin
    async def sync_skills(self) -> AsyncGenerator[Any, Any]:
        """Sync the skills of every provider account."""
        self.syncing = True
        yield
        try:
            count = await sync_accounts(self._skill_models)
            await self.load_skills()
            yield rx.toast.info(
                f"{count} Skills synchronisiert.",
                position="top-right",
            )
        except Exception as e:
            logger.error("Failed to sync skills: %s", e)
            yield rx.toast.error(
                "Fehler beim Synchronisieren der Skills.",
                position="top-right",
            )
        finally:
            self.syncing = False

    def _validate_upload(self, files: list[rx.UploadFile]) -> tuple[bool, str | None]:
        """Validate the uploaded file."""
        if not files:
            return False, "Bitte eine ZIP-Datei auswählen."

        filename = files[0].filename or "skill.zip"
        if not filename.endswith(".zip"):
            return False, "Nur ZIP-Dateien sind erlaubt."

        return True, None

    @requires_admin
    async def handle_upload(
        self, files: list[rx.UploadFile]
    ) -> AsyncGenerator[Any, Any]:
        """Upload a skill zip for the checked models."""
        if not self.upload_model_ids:
            yield rx.toast.error(_NO_MODEL_MSG, position="top-right")
            return

        is_valid, error = self._validate_upload(files)
        if not is_valid:
            yield rx.toast.error(error, position="top-right")
            return

        upload_file = files[0]
        filename = upload_file.filename or "skill.zip"

        self.uploading = True
        yield

        try:
            name, failed = await publish_skill(
                await upload_file.read(),
                filename,
                self.upload_model_ids,
                self._skill_models,
            )
            await self.load_skills()
            if failed:
                labels = ", ".join(
                    m.text for m in self._skill_models if m.model_id in failed
                )
                yield rx.toast.error(
                    f"Skill '{name}' konnte nicht für {labels} angelegt werden.",
                    position="top-right",
                )
            else:
                yield rx.toast.info(
                    f"Skill '{name}' wurde erstellt.",
                    position="top-right",
                )
            # Close modal and cleanup
            self.create_modal_open = False
            yield rx.clear_selected_files("skill_zip_upload")

        except SkillBundleError as e:
            logger.warning("Rejected skill upload: %s", e)
            yield rx.toast.error(str(e), position="top-right")
        except Exception as e:
            logger.error("Failed to create skill: %s", e)
            yield rx.toast.error(
                "Fehler beim Erstellen des Skills.",
                position="top-right",
            )
        finally:
            self.uploading = False

    @requires_admin
    async def set_skill_model(
        self, name: str, model_id: str, enabled: bool
    ) -> AsyncGenerator[Any, Any]:
        """Offer a skill on a model, or withdraw it."""
        self.updating_skill_name = name
        yield

        try:
            await set_availability(name, model_id, enabled, self._skill_models)
            await self.load_skills()
            yield rx.toast.info("Verfügbarkeit geändert.", position="top-right")
        except SkillBundleError as e:
            logger.warning("Cannot offer skill '%s': %s", name, e)
            yield rx.toast.error(str(e), position="top-right")
        except Exception as e:
            logger.error("Failed to change models of skill '%s': %s", name, e)
            yield rx.toast.error(
                "Fehler beim Ändern der Verfügbarkeit.",
                position="top-right",
            )
        finally:
            self.updating_skill_name = ""

    async def _update_copies(self, name: str, **values: Any) -> None:
        """Set the same values on every account's copy of a skill."""
        async with get_asyncdb_session() as session:
            for skill in await skill_repo.find_all_by_name(session, name):
                for key, value in values.items():
                    setattr(skill, key, value)

    @requires_admin
    async def update_skill_role(self, name: str, role: str) -> AsyncGenerator[Any, Any]:
        """Update the required role for a skill."""
        target_role = None if role in ["None", ""] else role
        self.updating_skill_name = name
        yield

        try:
            await self._update_copies(name, required_role=target_role)
            await self.load_skills()

            role_label = self.role_labels.get(
                target_role or "", target_role or "nicht eingeschränkt"
            )
            yield rx.toast.info(
                f"Rolle auf '{role_label}' geändert.",
                position="top-right",
            )
        except Exception as e:
            logger.error("Failed to update skill role: %s", e)
            yield rx.toast.error(
                "Fehler beim Ändern der Rolle.",
                position="top-right",
            )
        finally:
            self.updating_skill_name = ""

    @requires_admin
    async def delete_skill(self, name: str) -> AsyncGenerator[Any, Any]:
        """Delete a skill from all providers and the database."""
        try:
            await delete_everywhere(name, self._skill_models)
            await self.load_skills()
            yield rx.toast.info(
                f"Skill '{name}' wurde gelöscht.",
                position="top-right",
            )
        except Exception as e:
            logger.error("Failed to delete skill '%s': %s", name, e)
            yield rx.toast.error(
                "Fehler beim Löschen des Skills.",
                position="top-right",
            )

    @requires_admin
    async def toggle_skill_active(
        self, name: str, active: bool
    ) -> AsyncGenerator[Any, Any]:
        """Toggle the active status of a skill (optimistic)."""
        self.updating_skill_name = name
        original_skills = self.skills
        self.skills = [
            s.model_copy(update={"active": active}) if s.name == name else s
            for s in self.skills
        ]
        yield

        try:
            await self._update_copies(name, active=active)
            status = "aktiviert" if active else "deaktiviert"
            yield rx.toast.info(
                f"Skill wurde {status}.",
                position="top-right",
            )
        except Exception as e:
            # Revert on error
            self.skills = original_skills
            logger.error("Failed to toggle skill '%s': %s", name, e)
            yield rx.toast.error(
                "Fehler beim Ändern des Skill-Status.",
                position="top-right",
            )
        finally:
            self.updating_skill_name = ""
