"""What the thread list shows of a thread."""

from collections.abc import Iterable, Sequence
from typing import Final

from ag_ui.core import TextInputContent, UserMessage
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    TextContent,
    UserPromptPart,
)

# The store also holds threads of other CopilotKit agents of the same user.
METADATA_KEY: Final = "assistant"
MAX_TITLE_CHARS: Final = 100


def is_question(message: ModelMessage) -> bool:
    return isinstance(message, ModelRequest) and any(
        isinstance(part, UserPromptPart) for part in message.parts
    )


def _one_line(texts: Iterable[str]) -> str:
    return " ".join(" ".join(texts).split())


def _question_text(message: ModelMessage) -> str:
    texts: list[str] = []
    for part in message.parts:
        if not isinstance(part, UserPromptPart):
            continue
        items = [part.content] if isinstance(part.content, str) else part.content
        for item in items:
            if isinstance(item, str):
                texts.append(item)
            elif isinstance(item, TextContent):
                texts.append(item.content)
    return _one_line(texts)


def thread_title(messages: Sequence[ModelMessage]) -> str:
    """The beginning of the first question."""
    questions = (_question_text(m) for m in messages if is_question(m))
    return next((text for text in questions if text), "")[:MAX_TITLE_CHARS]


def question_title(question: UserMessage) -> str:
    """The same for a question that is not stored yet."""
    content = question.content
    if isinstance(content, str):
        return _one_line([content])[:MAX_TITLE_CHARS]
    texts = (part.text for part in content if isinstance(part, TextInputContent))
    return _one_line(texts)[:MAX_TITLE_CHARS]
