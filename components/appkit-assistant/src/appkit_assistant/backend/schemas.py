import uuid
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field


class ChunkType(StrEnum):
    """Enum for chunk types."""

    TEXT = "text"  # default
    ANNOTATION = "annotation"  # for text annotations
    IMAGE = "image"
    IMAGE_PARTIAL = "image_partial"  # for streaming image generation
    THINKING = "thinking"  # when the model is "thinking" / reasoning
    THINKING_RESULT = "thinking_result"  # when the "thinking" is done
    ACTION = "action"  # when the user needs to take action
    TOOL_RESULT = "tool_result"  # result from a tool
    TOOL_CALL = "tool_call"  # calling a tool
    PROCESSING = "processing"  # file processing status
    COMPLETION = "completion"  # when response generation is complete
    AUTH_REQUIRED = "auth_required"  # user needs to authenticate (MCP)
    ERROR = "error"  # when an error occurs
    LIFECYCLE = "lifecycle"
    MCP_APP_VIEW = "mcp_app_view"  # MCP App interactive view
    A2UI_VIEW = "a2ui_view"  # A2UI surface from an MCP server (org.a2ui/ui)


class ProcessingStatistics(BaseModel):
    """Statistics about the processing request."""

    input_tokens: int | None = None
    output_tokens: int | None = None
    tool_uses: dict[str, int] = {}
    model: str | None = None
    processor: str | None = None


class Chunk(BaseModel):
    """Model for text chunks."""

    type: ChunkType
    text: str
    chunk_metadata: dict[str, str | None] = {}
    statistics: ProcessingStatistics | None = None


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
    MCP_APP = "mcp_app"  # MCP App interactive view


class Message(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    text: str
    original_text: str | None = None  # To store original text if edited
    editable: bool = False
    type: MessageType
    done: bool = False
    attachments: list[str] = []  # List of filenames for display
    annotations: list[str] = []  # List of file citations/annotations
    mcp_app_views: list["McpAppViewData"] = []  # MCP App views for this message
    a2ui_views: list["A2uiViewData"] = []  # A2UI surfaces for this message


class ThinkingType(StrEnum):
    REASONING = "reasoning"
    TOOL_CALL = "tool_call"
    PROCESSING = "processing"


class ThinkingStatus(StrEnum):
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    ERROR = "error"


class Thinking(BaseModel):
    type: ThinkingType
    id: str  # reasoning_session_id or tool_id
    text: str
    status: ThinkingStatus = ThinkingStatus.IN_PROGRESS
    tool_name: str | None = None
    parameters: str | None = None
    result: str | None = None
    error: str | None = None


class AIModel(BaseModel):
    id: str
    text: str
    icon: str = "codesandbox"
    stream: bool = False
    tenant_key: str = ""
    project_id: int = 0
    model: str = "default"
    temperature: float = 0.05
    supports_tools: bool = False
    supports_attachments: bool = False
    supports_search: bool = False
    supports_skills: bool = False
    keywords: list[str] = []
    requires_role: str | None = None
    active: bool = True


class Suggestion(BaseModel):
    prompt: str
    icon: str = ""


class UploadedFile(BaseModel):
    """Model for tracking uploaded files in the composer."""

    filename: str
    file_path: str
    size: int = 0


class ThreadModel(BaseModel):
    thread_id: str
    title: str = ""
    active: bool = False
    state: ThreadStatus = ThreadStatus.NEW
    prompt: str | None = ""
    messages: list[Message] = []
    ai_model: str = ""
    mcp_server_ids: list[int] = []
    skill_openai_ids: list[str] = []


class MCPAuthType(StrEnum):
    """Enum for MCP server authentication types."""

    NONE = "none"
    API_KEY = "api_key"
    OAUTH_DISCOVERY = "oauth_discovery"


class CommandDefinition(BaseModel):
    """Model for slash command definitions in the command palette."""

    id: str  # Unique command identifier (e.g., "teach", "evaluate")
    label: str  # Display label (e.g., "/teach")
    description: str = ""  # Optional description shown in palette
    icon: str = ""  # Optional icon name
    is_editable: bool = False  # True only for user's own prompts
    user_id: int = 0  # Owner user ID for prompts
    mcp_server_ids: list[int] = []  # MCP servers to auto-select
    skill_ids: list[int] = []  # Skills to auto-select (only on supporting models)


class McpAppToolInfo(BaseModel):
    """Metadata for an MCP tool that has a UI (App) view."""

    tool_name: str
    resource_uri: str
    visibility: list[str] = []
    server_id: int
    server_label: str
    input_schema: dict[str, Any] = {}


class McpAppResource(BaseModel):
    """Resource fetched from an MCP server for App rendering."""

    uri: str
    html_content: str
    csp: dict[str, str] | None = None
    permissions: dict[str, bool] | None = None
    prefers_border: bool | None = None


class McpAppViewData(BaseModel):
    """Data for rendering an MCP App view in the conversation."""

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    server_id: int
    server_name: str
    resource_uri: str
    tool_name: str
    tool_input: dict[str, Any] = {}
    tool_result: dict[str, Any] | None = None
    html_content: str | None = None
    csp: dict[str, str] | None = None
    permissions: dict[str, bool] | None = None
    prefers_border: bool | None = None


class A2uiToolInfo(BaseModel):
    """A tool whose result renders as an A2UI surface (``org.a2ui/ui``)."""

    tool_name: str
    resource_uris: list[str] = []
    surface_id: str | None = None
    server_id: int
    server_label: str


class A2uiViewData(BaseModel):
    """Data for rendering an A2UI surface in the conversation.

    ``messages_json`` holds the A2UI message array as a JSON string so the
    frontend component can take it as a plain prop.
    """

    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    server_id: int
    server_name: str
    tool_name: str
    surface_id: str
    messages_json: str


# Resolve forward reference in Message
Message.model_rebuild()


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
