"""Turn stored Gemini skills into an Interactions remote ``environment``.

Skill files are mounted inline (base64) below ``.agents/skills/<name>/`` and
code execution is enabled so the model can read ``SKILL.md`` and run scripts.
"""

import base64
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final

from appkit_assistant.backend.database.models import Skill
from appkit_assistant.backend.services.skill_bundle import (
    SKILL_FILE,
    read_bundle_files,
)

logger = logging.getLogger(__name__)

SKILLS_BASE_PATH: Final[str] = ".agents/skills"
MAX_INLINE_BUNDLE_BYTES: Final[int] = 5 * 1024 * 1024


class SkillsTooLargeError(ValueError):
    """Raised when the selected skills exceed the inline size cap."""


@dataclass(frozen=True)
class SkillsEnvironment:
    """Environment, tool and prompt section for a skills-enabled request."""

    environment: dict[str, Any]
    tool: dict[str, Any]
    prompt: str


def _skills_prompt(skills: Sequence[Skill]) -> str:
    lines = [
        "## Skills",
        "The following skills are installed in your code execution environment. "
        "When a task matches a skill, first read its SKILL.md with code execution "
        "and follow its instructions.",
    ]
    lines.extend(
        f"- {s.name}: {s.description or ''} ({SKILLS_BASE_PATH}/{s.name}/{SKILL_FILE})"
        for s in skills
    )
    return "\n".join(lines)


def build_skills_environment(skills: Sequence[Skill]) -> SkillsEnvironment | None:
    """Build the environment for *skills* (rows that carry a bundle).

    Returns None when no skill has a bundle.

    Raises:
        SkillsTooLargeError: If the combined files exceed the inline cap.
    """
    usable = [s for s in skills if s.bundle]
    if not usable:
        return None

    sources: list[dict[str, str]] = []
    total = 0
    for skill in usable:
        for rel_path, content in read_bundle_files(skill.bundle or b""):
            total += len(content)
            if total > MAX_INLINE_BUNDLE_BYTES:
                limit_mb = MAX_INLINE_BUNDLE_BYTES // (1024 * 1024)
                raise SkillsTooLargeError(
                    f"Die gewählten Skills sind zu groß (max. {limit_mb} MB)."
                )
            sources.append(
                {
                    "type": "inline",
                    "target": f"{SKILLS_BASE_PATH}/{skill.name}/{rel_path}",
                    "content": base64.b64encode(content).decode("ascii"),
                    "encoding": "base64",
                }
            )

    logger.debug("Mounting %d skill file(s), %d bytes", len(sources), total)
    return SkillsEnvironment(
        environment={"type": "remote", "sources": sources},
        tool={"type": "code_execution"},
        prompt=_skills_prompt(usable),
    )
