"""The chat models an administrator configured."""

import logging
from dataclasses import dataclass, field
from typing import Final, Self

from appkit_assistant.backend.database.models import AssistantAIModel
from appkit_assistant.backend.database.repositories import ai_model_repo
from appkit_auth.users import User
from appkit_commons.database.session import get_asyncdb_session

logger = logging.getLogger(__name__)

PLACEHOLDER_TYPE: Final = "lorem_ipsum"
PROVIDER_TYPES: Final = frozenset(
    {
        "openai",
        "claude",
        "gemini",
        "perplexity",
        "groq",
        "openrouter",
        "zai",
        "sambanova",
        "cloudflare",
        "cohere",
        "ollama",
        PLACEHOLDER_TYPE,
    }
)
"""What ``processor_type`` may be; ``providers.PROVIDERS`` implements them."""
_KEYLESS: Final = frozenset({"ollama", PLACEHOLDER_TYPE})
_ADDRESS_PER_ACCOUNT: Final = frozenset({"cloudflare"})


@dataclass(frozen=True)
class ChatModel:
    """One row of the model table. Equal rows share one provider client."""

    model_id: str
    label: str
    name: str
    """The provider's name for the model."""
    provider: str
    icon: str = "codesandbox"
    temperature: float = 0.05
    stream: bool = True
    supports_tools: bool = False
    supports_attachments: bool = False
    supports_search: bool = False
    supports_skills: bool = False
    requires_role: str | None = None
    api_key: str | None = field(default=None, repr=False)
    base_url: str | None = None
    on_azure: bool = False
    enable_tracking: bool = True

    @classmethod
    def from_row(cls, row: AssistantAIModel) -> Self:
        return cls(
            model_id=row.model_id,
            label=row.text,
            name=row.model,
            provider=row.processor_type,
            icon=row.icon,
            temperature=row.temperature,
            stream=row.stream,
            supports_tools=row.supports_tools,
            supports_attachments=row.supports_attachments,
            supports_search=row.supports_search,
            supports_skills=row.supports_skills,
            requires_role=row.requires_role,
            api_key=row.api_key or None,
            base_url=row.base_url or None,
            on_azure=row.on_azure,
            enable_tracking=row.enable_tracking,
        )

    @property
    def usable(self) -> bool:
        has_key = self.api_key is not None or self.provider in _KEYLESS
        has_address = (
            self.base_url is not None or self.provider not in _ADDRESS_PER_ACCOUNT
        )
        return self.provider in PROVIDER_TYPES and has_key and has_address

    def allows(self, user: User) -> bool:
        return self.requires_role is None or self.requires_role in user.roles


async def available_models(user: User) -> list[ChatModel]:
    """The active models ``user`` may use, by label.

    Read from the database each time, so a change in the admin UI applies to
    the next run in every process.
    """
    async with get_asyncdb_session() as session:
        rows = await ai_model_repo.find_all_active_ordered_by_text(session)
        models = [ChatModel.from_row(row) for row in rows]
    return [model for model in models if model.usable and model.allows(user)]


def default_model(models: list[ChatModel], preferred: str = "") -> ChatModel | None:
    """The configured default, else the first model that is not a placeholder."""
    by_id = {model.model_id: model for model in models}
    if preferred in by_id:
        return by_id[preferred]
    real = (model for model in models if model.provider != PLACEHOLDER_TYPE)
    return next(real, models[0] if models else None)
