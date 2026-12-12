"""Skills selection mixin for ThreadState.

Handles loading, toggling, and applying skill selections.
"""

import logging

from appkit_assistant.backend.database.repositories import (
    ai_model_repo,
    skill_repo,
)
from appkit_assistant.backend.schemas import SkillModel
from appkit_assistant.backend.services.skill_availability import (
    SKILL_PROVIDERS,
    is_visible,
)
from appkit_commons.database.session import get_asyncdb_session
from appkit_user.authentication.states import UserSession

logger = logging.getLogger(__name__)


class SkillsMixin:
    """Mixin for skill selection management.

    Expects state vars: ``selected_skills``,
    ``available_skills_for_selection``, ``temp_selected_skill_ids``,
    ``skill_selection_state``, ``modal_active_tab``, ``selected_model``.
    """

    async def load_available_skills_for_user(self) -> None:
        """Load active skills filtered by user roles and selected model."""
        user_session = await self.get_state(UserSession)
        user = await user_session.authenticated_user
        user_roles: list[str] = user.roles if user else []

        async with get_asyncdb_session() as session:
            db_model = None
            if self.selected_model:
                db_model = await ai_model_repo.find_by_model_id(
                    session, self.selected_model
                )

            skills = await skill_repo.find_all_active_ordered_by_name(session)
            if db_model and db_model.processor_type in SKILL_PROVIDERS:
                skills = [s for s in skills if is_visible(s, db_model)]

            filtered = [
                SkillModel.model_validate(s)
                for s in skills
                if not s.required_role or s.required_role in user_roles
            ]
            self.available_skills_for_selection = filtered

        self._remap_selected_skills()

    def _remap_selected_skills(self) -> None:
        """Keep the selection by name: each provider has its own skill ids."""
        names = {skill.name for skill in self.selected_skills}
        if not names:
            return
        self.selected_skills = [
            s for s in self.available_skills_for_selection if s.name in names
        ]
        ids = [s.openai_id for s in self.selected_skills]
        self.temp_selected_skill_ids = ids
        self.skill_selection_state = dict.fromkeys(ids, True)

    def set_modal_active_tab(self, tab: str | list[str]) -> None:
        """Set the active tab in the tools modal."""
        if isinstance(tab, list):
            self.modal_active_tab = tab[0] if tab else "tools"
        else:
            self.modal_active_tab = tab

    def toggle_skill_selection(self, openai_id: str, selected: bool) -> None:
        """Toggle skill selection in the modal."""
        self.skill_selection_state[openai_id] = selected
        if selected and openai_id not in self.temp_selected_skill_ids:
            self.temp_selected_skill_ids.append(openai_id)
        elif not selected and openai_id in self.temp_selected_skill_ids:
            self.temp_selected_skill_ids.remove(openai_id)

    def apply_skill_selection(self) -> None:
        """Apply the temporary skill selection."""
        self.selected_skills = [
            skill
            for skill in self.available_skills_for_selection
            if skill.openai_id in self.temp_selected_skill_ids
        ]

    def deselect_all_skills(self) -> None:
        """Deselect all skills in the modal."""
        self.skill_selection_state = {}
        self.temp_selected_skill_ids = []

    def _restore_skill_selection(self, skill_ids: list[str]) -> None:
        """Restore skill selection state from a list of openai IDs."""
        if not skill_ids:
            self.selected_skills = []
            self.temp_selected_skill_ids = []
            self.skill_selection_state = {}
            return

        self.selected_skills = [
            skill
            for skill in self.available_skills_for_selection
            if skill.openai_id in skill_ids
        ]
        self.temp_selected_skill_ids = list(skill_ids)
        self.skill_selection_state = dict.fromkeys(skill_ids, True)
