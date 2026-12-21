"""Build the stateless Interactions input from messages and attachments."""

import base64
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from appkit_assistant.backend.schemas import Message, MessageType
from appkit_assistant.backend.services.file_validation import FileValidationService

logger = logging.getLogger(__name__)

# Office formats Gemini cannot read natively (no converter on purpose)
UNSUPPORTED_EXTENSIONS: Final[frozenset[str]] = frozenset({"docx", "xlsx", "pptx"})
TEXT_EXTENSIONS: Final[frozenset[str]] = frozenset({"md", "csv", "txt"})
CONTENT_STEP_TYPES: Final[frozenset[str]] = frozenset({"user_input", "model_output"})


@dataclass
class ConversationInput:
    """Interactions steps plus the system messages found in the history."""

    steps: list[dict[str, Any]] = field(default_factory=list)
    system_messages: list[str] = field(default_factory=list)


@dataclass
class AttachmentResult:
    """Content blocks for the current turn and the files Gemini cannot read."""

    blocks: list[dict[str, Any]] = field(default_factory=list)
    unsupported: list[str] = field(default_factory=list)


def build_conversation(messages: list[Message]) -> ConversationInput:
    """Convert app messages to ``user_input`` / ``model_output`` steps."""
    result = ConversationInput()
    for msg in messages:
        match msg.type:
            case MessageType.SYSTEM:
                result.system_messages.append(msg.text)
            case MessageType.HUMAN:
                result.steps.append(_step("user_input", msg.text))
            case MessageType.ASSISTANT:
                result.steps.append(_step("model_output", msg.text))
    return result


def _step(step_type: str, text: str) -> dict[str, Any]:
    return {"type": step_type, "content": [{"type": "text", "text": text}]}


def build_system_instruction(base: str | None, system_messages: list[str]) -> str:
    """Join the generated system prompt with system messages from the thread."""
    return "\n".join(part for part in (base, *system_messages) if part)


def build_attachment_blocks(
    files: list[str], validator: FileValidationService
) -> AttachmentResult:
    """Read local files into Interactions content blocks and delete them.

    Images become ``image`` blocks, PDF a ``document`` block and md/csv a
    ``text`` block with a filename header. Office files are reported in
    ``unsupported``.
    """
    result = AttachmentResult()
    for file_path in files:
        path = Path(file_path)
        try:
            is_valid, error = validator.validate_file(file_path)
            if not is_valid:
                logger.warning("Skipping invalid file %s: %s", file_path, error)
                continue
            ext = validator.get_file_extension(file_path)
            if ext in UNSUPPORTED_EXTENSIONS:
                result.unsupported.append(path.name)
                continue
            block = _file_block(path, ext, validator)
            if block:
                result.blocks.append(block)
        except Exception as e:
            logger.error("Failed to process file %s: %s", file_path, e)
        finally:
            try:
                path.unlink(missing_ok=True)
            except Exception as e:
                logger.warning("Failed to delete local file %s: %s", file_path, e)
    return result


def _file_block(
    path: Path, ext: str, validator: FileValidationService
) -> dict[str, Any] | None:
    data = path.read_bytes()
    mime_type = validator.get_media_type(str(path))
    if ext in validator.IMAGE_EXTENSIONS or ext == "pdf":
        return {
            "type": "image" if ext != "pdf" else "document",
            "data": base64.b64encode(data).decode("ascii"),
            "mime_type": mime_type,
        }
    if ext in TEXT_EXTENSIONS:
        text = data.decode("utf-8", errors="replace")
        return {"type": "text", "text": f"Datei: {path.name}\n\n{text}"}
    return None


def prepend_to_last_user_step(
    steps: list[dict[str, Any]], blocks: list[dict[str, Any]]
) -> None:
    """Prepend *blocks* to the last ``user_input`` step (current turn only)."""
    if not blocks:
        return
    for step in reversed(steps):
        if step.get("type") == "user_input":
            step["content"] = [*blocks, *step.get("content", [])]
            return
    steps.append({"type": "user_input", "content": list(blocks)})


def drop_empty_text(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Remove blank text blocks and the content steps they leave empty.

    The API rejects a text block without text ("Missing text in content of
    type text"). They come from empty history messages, attachment-only turns
    and streamed model steps that never received a text delta.
    """
    cleaned: list[dict[str, Any]] = []
    for raw in steps:
        step = _without_blank_text(_without_blank_text(raw, "content"), "summary")
        if step.get("type") in CONTENT_STEP_TYPES and not step.get("content"):
            continue
        cleaned.append(step)
    return cleaned


def _without_blank_text(step: dict[str, Any], key: str) -> dict[str, Any]:
    blocks = step.get(key)
    if not isinstance(blocks, list):
        return step
    kept = [b for b in blocks if not _is_blank_text(b)]
    if len(kept) == len(blocks):
        return step
    if kept:
        return {**step, key: kept}
    return {k: v for k, v in step.items() if k != key}


def _is_blank_text(block: Any) -> bool:
    return (
        isinstance(block, dict)
        and block.get("type") == "text"
        and not (block.get("text") or "").strip()
    )
