"""The contract between the assistant and a model provider."""

from dataclasses import dataclass, field
from typing import Any, Protocol

from pydantic_ai.capabilities import AbstractCapability
from pydantic_ai.models import Model
from pydantic_ai.settings import ModelSettings

from appkit_copilotkit_assistant.chat.models import ChatModel


@dataclass(frozen=True)
class SkillRef:
    """A skill the user picked, as its provider needs it."""

    name: str
    description: str
    remote_id: str
    bundle: bytes | None = field(default=None, repr=False)


@dataclass(frozen=True)
class RunFeatures:
    """Optional abilities one run asks its provider for."""

    web_search: bool = False
    skills: tuple[SkillRef, ...] = ()


@dataclass(frozen=True)
class ProviderPlan:
    """How a provider delivers the features of one run."""

    settings: ModelSettings
    capabilities: tuple[AbstractCapability[Any], ...] = ()
    instructions: str | None = None


class Provider(Protocol):
    def build(self, model: ChatModel) -> Model:
        """The pydantic-ai model; the caller caches it per configuration."""
        ...

    def plan(self, model: ChatModel, features: RunFeatures) -> ProviderPlan:
        """Settings and native tools of one run."""
        ...
