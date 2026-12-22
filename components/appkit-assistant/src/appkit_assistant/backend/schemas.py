import uuid
from enum import StrEnum

from pydantic import BaseModel, Field


class ThreadStatus(StrEnum):
    """Enum for thread status."""

    NEW = "new"
    ACTIVE = "active"
    IDLE = "idle"
    WAITING = "waiting"
    ERROR = "error"
    DELETED = "deleted"
    ARCHIVED = "archived"


class MessageType(StrEnum):
    """Enum for message types."""

    HUMAN = "human"
    SYSTEM = "system"
    ASSISTANT = "assistant"
    TOOL_USE = "tool_use"
    ERROR = "error"
    INFO = "info"
    WARNING = "warning"
    MCP_APP = "mcp_app"


class Message(BaseModel):
    """What is read of a message in ``AssistantThread.messages``."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    text: str
    type: MessageType
    attachments: list[str] = []
    """File names."""


class Suggestion(BaseModel):
    prompt: str
    icon: str = ""


class MCPAuthType(StrEnum):
    """Enum for MCP server authentication types."""

    NONE = "none"
    API_KEY = "api_key"
    OAUTH_DISCOVERY = "oauth_discovery"


class SkillModel(BaseModel):
    """Pydantic model for a Skill (OpenAI or Gemini) used in UI State."""

    model_config = {"from_attributes": True}

    id: int = 0
    openai_id: str = ""
    name: str = ""
    description: str | None = None
    default_version: str = "1"
    latest_version: str = "1"
    active: bool = True
    required_role: str | None = None
    api_key_hash: str | None = None
    provider: str = "openai"
    model_ids: list[str] | None = None


class MCPServerConfigModel(BaseModel):
    """Pydantic model for MCP server configuration used in UI State."""

    model_config = {"from_attributes": True}

    id: int = 0
    name: str = ""
    description: str | None = ""
    url: str = ""
    headers: str = ""
    prompt: str | None = ""
    auth_type: str = MCPAuthType.NONE
    discovery_url: str | None = None
    oauth_client_id: str | None = None
    oauth_client_secret: str | None = None
    oauth_issuer: str | None = None
    oauth_authorize_url: str | None = None
    oauth_token_url: str | None = None
    oauth_scopes: str | None = None
    active: bool = True
    required_role: str | None = None
    inject_user_id: bool = True


class AssistantAIModelConfigModel(BaseModel):
    """Pydantic model for AI Model configuration used in UI State."""

    model_config = {"from_attributes": True}

    id: int | None = None
    model_id: str
    text: str
    icon: str = "codesandbox"
    model: str = "default"
    processor_type: str = "openai"
    stream: bool = False
    temperature: float = 0.05
    supports_tools: bool = False
    supports_attachments: bool = False
    supports_search: bool = False
    supports_skills: bool = False
    active: bool = True
    requires_role: str | None = None
    api_key: str | None = None
    base_url: str | None = None
    on_azure: bool = False
