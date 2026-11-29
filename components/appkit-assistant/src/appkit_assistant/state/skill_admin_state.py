"""State management for skill administration."""

import logging
from collections.abc import AsyncGenerator
from typing import Any

import reflex as rx

from appkit_assistant.backend.database.repositories import ai_model_repo, skill_repo
from appkit_assistant.backend.schemas import AssistantAIModelConfigModel, SkillModel
from appkit_assistant.backend.services.skill_service import (
    compute_api_key_hash,
    get_skill_service,
)
from appkit_commons.database.session import get_asyncdb_session
from appkit_user.authentication.access import admin_state
from appkit_user.authentication.decorators import requires_admin

logger = logging.getLogger(__name__)


@admin_state
class SkillAdminState(rx.State):
    """State for the admin skill management page."""

    # Data State
    skills: list[SkillModel] = []
    available_roles: list[dict[str, str]] = []
    role_labels: dict[str, str] = {}

    # Model selection
    skill_models: list[AssistantAIModelConfigModel] = []
    selected_model_id: str = ""

    # UI State
    loading: bool = False
    syncing: bool = False
    search_filter: str = ""
    create_modal_open: bool = False
    uploading: bool = False

    # Helpers
    updating_role_skill_id: int | None = None
    updating_active_skill_id: int | None = None

    @rx.event
    def set_search_filter(self, value: str) -> None:
        """Set the search filter value."""
        self.search_filter = value

    @rx.var
    def filtered_skills(self) -> list[SkillModel]:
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
        """Open the create skill modal."""
        yield rx.clear_selected_files("skill_zip_upload")
        self.create_modal_open = True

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
    # Model selector helpers
    # ------------------------------------------------------------------

    @rx.var
    def skill_model_options(self) -> list[dict[str, str]]:
        """Return select options for skill-capable models."""
        return [{"value": m.model_id, "label": m.text} for m in self.skill_models]

    @rx.var
    def has_skill_models(self) -> bool:
        """Whether any skill-capable models exist."""
        return len(self.skill_models) > 0

    def _get_selected_model(self) -> AssistantAIModelConfigModel | None:
        """Return the AssistantAIModelConfigModel matching selected_model_id."""
        if not self.selected_model_id:
            return None
        return next(
            (m for m in self.skill_models if m.model_id == self.selected_model_id),
            None,
        )

    @requires_admin
    async def load_skill_models(self) -> None:
        """Load all OpenAI models that support skills."""
        async with get_asyncdb_session() as session:
            models = await ai_model_repo.find_all_skill_capable(session)
            session.expunge_all()
        self.skill_models = [
            AssistantAIModelConfigModel.model_validate(m) for m in models
        ]

        # Auto-select first model if nothing selected yet
        if not self.selected_model_id and self.skill_models:
            self.selected_model_id = self.skill_models[0].model_id

    @rx.event
    @requires_admin
    async def set_selected_model(self, model_id: str) -> AsyncGenerator[Any, Any]:
        """Change the selected model and reload skills for that model."""
        self.selected_model_id = model_id
        yield
        await self.load_skills()

    @requires_admin
    async def load_skills(self) -> None:
        """Load skills from the database filtered by the selected model's API key."""
        self.loading = True
        try:
            model = self._get_selected_model()
            async with get_asyncdb_session() as session:
                if model and model.api_key:
                    key_hash = compute_api_key_hash(model.api_key)
                    items = await skill_repo.find_all_by_api_key_hash(session, key_hash)
                else:
                    items = await skill_repo.find_all_ordered_by_name(session)
                # Convert DB models to Pydantic models for State
                self.skills = [SkillModel.model_validate(s) for s in items]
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
        """Sync all skills from the OpenAI API for the selected model."""
        model = self._get_selected_model()
        if not model or not model.api_key:
            yield rx.toast.error(
                "Bitte ein Modell mit gültigem API-Key auswählen.",
                position="top-right",
            )
            return

        self.syncing = True
        yield
        try:
            service = get_skill_service()
            async with get_asyncdb_session() as session:
                count = await service.sync_all_skills(
                    session,
                    api_key=model.api_key,
                    base_url=model.base_url,
                )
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
        """Handle zip file upload to create a new skill."""
        model = self._get_selected_model()
        if not model or not model.api_key:
            yield rx.toast.error(
                "Bitte ein Modell mit gültigem API-Key auswählen.",
                position="top-right",
            )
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
            file_bytes = await upload_file.read()
            service = get_skill_service()

            async with get_asyncdb_session() as session:
                result = await service.create_or_update_skill(
                    session,
                    file_bytes,
                    filename,
                    api_key=model.api_key,
                    base_url=model.base_url,
                )
                # Sync the newly created skill into the DB
                await service.sync_skill(
                    session,
                    result["id"],
                    api_key=model.api_key,
                    base_url=model.base_url,
                )

            await self.load_skills()
            yield rx.toast.info(
                f"Skill '{result['name']}' wurde erstellt.",
                position="top-right",
            )
            # Close modal and cleanup
            self.create_modal_open = False
            yield rx.clear_selected_files("skill_zip_upload")

        except Exception as e:
            logger.error("Failed to create skill: %s", e)
            yield rx.toast.error(
                "Fehler beim Erstellen des Skills.",
                position="top-right",
            )
        finally:
            self.uploading = False

    @requires_admin
    async def update_skill_role(
        self, skill_id: int, role: str
    ) -> AsyncGenerator[Any, Any]:
        """Update the required role for a skill."""
        target_role = None if role in ["None", ""] else role
        self.updating_role_skill_id = skill_id
        yield

        try:
            async with get_asyncdb_session() as session:
                await skill_repo.update_required_role(session, skill_id, target_role)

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
            self.updating_role_skill_id = None

    @requires_admin
    async def delete_skill(self, skill_id: int) -> AsyncGenerator[Any, Any]:
        """Delete a skill from OpenAI and the database."""
        try:
            model = self._get_selected_model()
            service = get_skill_service()
            async with get_asyncdb_session() as session:
                name = await service.delete_skill_full(
                    session,
                    skill_id,
                    api_key=model.api_key if model else None,
                    base_url=model.base_url if model else None,
                )
            await self.load_skills()
            yield rx.toast.info(
                f"Skill '{name}' wurde gelöscht.",
                position="top-right",
            )
        except Exception as e:
            logger.error("Failed to delete skill %d: %s", skill_id, e)
            yield rx.toast.error(
                "Fehler beim Löschen des Skills.",
                position="top-right",
            )

    @requires_admin
    async def toggle_skill_active(
        self, skill_id: int, active: bool
    ) -> AsyncGenerator[Any, Any]:
        """Toggle the active status of a skill (optimistic)."""
        self.updating_active_skill_id = skill_id
        original_skills = self.skills
        yield

        # Optimistic update: create new list with updated item
        # Using model_copy (Pydantic V2)
        self.skills = [
            s.model_copy(update={"active": active}) if s.id == skill_id else s
            for s in self.skills
        ]
        yield

        try:
            async with get_asyncdb_session() as session:
                skill = await skill_repo.find_by_id(session, skill_id)
                if not skill:
                    # Revert if not found
                    self.skills = original_skills
                    yield rx.toast.error(
                        "Skill nicht gefunden.",
                        position="top-right",
                    )
                    return

                skill.active = active
                await skill_repo.save(session, skill)

            status = "aktiviert" if active else "deaktiviert"
            yield rx.toast.info(
                f"Skill wurde {status}.",
                position="top-right",
            )
        except Exception as e:
            # Revert on error
            self.skills = original_skills
            logger.error("Failed to toggle skill %d: %s", skill_id, e)
            yield rx.toast.error(
                "Fehler beim Ändern des Skill-Status.",
                position="top-right",
            )
        finally:
            self.updating_active_skill_id = None
