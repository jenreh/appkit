"""Mount skills into the remote environment of a Gemini run.

Skill files are sent inline below ``.agents/skills/<name>/`` and code
execution is enabled, so the model can read ``SKILL.md`` and run scripts.
"""

import base64
import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Final

from appkit_assistant.backend.services.skill_bundle import (
    SKILL_FILE,
    read_bundle_files,
)
from appkit_copilotkit_assistant.chat.providers.base import SkillRef
from appkit_copilotkit_assistant.runtime import RunRejectedError

logger = logging.getLogger(__name__)

SKILLS_PATH: Final = ".agents/skills"
MAX_INLINE_BYTES: Final = 5 * 1024 * 1024


@dataclass(frozen=True)
class SkillsEnvironment:
    environment: dict[str, Any]
    tool: dict[str, Any]
    prompt: str


def _prompt(skills: Sequence[SkillRef]) -> str:
    lines = [
        "## Skills",
        "The following skills are installed in your code execution environment. "
        "When a task matches a skill, first read its SKILL.md with code execution "
        "and follow its instructions.",
    ]
    lines.extend(
        f"- {skill.name}: {skill.description} ({SKILLS_PATH}/{skill.name}/{SKILL_FILE})"
        for skill in skills
    )
    return "\n".join(lines)


def _inline_file(target: str, content: bytes) -> dict[str, str]:
    return {
        "type": "inline",
        "target": target,
        "content": base64.b64encode(content).decode("ascii"),
        "encoding": "base64",
    }


def build_skills_environment(skills: Sequence[SkillRef]) -> SkillsEnvironment | None:
    """The environment for the skills that have a bundle, if there are any.

    Raises:
        RunRejectedError: If the files together exceed ``MAX_INLINE_BYTES``.
    """
    usable = [skill for skill in skills if skill.bundle]
    if not usable:
        return None
    files = [
        (f"{SKILLS_PATH}/{skill.name}/{path}", content)
        for skill in usable
        for path, content in read_bundle_files(skill.bundle or b"")
    ]
    total = sum(len(content) for _, content in files)
    if total > MAX_INLINE_BYTES:
        raise RunRejectedError(
            "skills_too_large", "The selected skills are too large for this model"
        )
    logger.debug("Mounting %d skill files, %d bytes", len(files), total)
    return SkillsEnvironment(
        environment={
            "type": "remote",
            "sources": [_inline_file(target, content) for target, content in files],
        },
        tool={"type": "code_execution"},
        prompt=_prompt(usable),
    )
