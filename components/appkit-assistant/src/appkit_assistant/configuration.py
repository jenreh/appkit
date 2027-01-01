"""Settings below ``app.assistant``, and where the app serves the assistant."""

from dataclasses import dataclass

from pydantic import Field, SecretStr

from appkit_commons.configuration import BaseConfig
from appkit_commons.registry import service_registry


class EmbeddingConfig(BaseConfig):
    """An OpenAI-compatible embedding model for the file search.

    One model serves all users. After a change, run
    ``appkit-assistant reindex-files``.
    """

    model: str
    api_key: SecretStr
    base_url: str | None = None
    dimensions: int | None = Field(default=None, gt=0)
    texts_per_minute: int | None = Field(default=None, gt=0)
    """The provider's limit, for each server process. A file with more passages
    gets its vectors in the background and is searched by words until then."""


class FilesConfig(BaseConfig):
    """Limits of uploaded files and how models get to see them."""

    max_file_size_mb: int = Field(default=50, gt=0)
    max_files_per_thread: int = Field(default=10, gt=0)
    retention_days: int = Field(default=30, gt=0)
    cleanup_interval_minutes: int = Field(default=60, gt=0)

    extraction_timeout_s: float = Field(default=60, gt=0)
    max_text_chars: int = Field(default=2_000_000, gt=0)
    """Text kept of one file; the rest is not readable for a model."""

    native_max_mb: int = Field(default=20, ge=0)
    """Images and PDFs one request may carry in their original form."""
    native_pdf_max_pages: int = Field(default=30, ge=0)
    """Longer PDFs are searched instead of sent whole with each request."""
    inline_max_chars: int = Field(default=20_000, ge=0)
    """File text one request may carry in full."""

    embedding: EmbeddingConfig | None = None
    """Adds search by meaning; without it, files are searched by words only."""

    @property
    def max_file_bytes(self) -> int:
        return self.max_file_size_mb * 1024 * 1024

    @property
    def native_max_bytes(self) -> int:
        return self.native_max_mb * 1024 * 1024


class AssistantConfig(BaseConfig):
    default_model: str = ""
    """Id of the model that is selected first; empty means the first one."""
    files: FilesConfig = FilesConfig()


@dataclass(frozen=True)
class AssistantPaths:
    """Where the browser finds the assistant, without the ``frontend_path``.

    An app that serves it somewhere else registers an instance in the service
    registry before it draws its pages.
    """

    api: str = "/api/assistant"
    """Prefix of the REST routes as the browser calls them."""
    mcp_callback: str = "/assistant/mcp/callback"
    """The page that completes the sign-in at an MCP server."""


def assistant_paths() -> AssistantPaths:
    """The registered paths, or the usual ones."""
    registry = service_registry()
    if registry.has(AssistantPaths):
        return registry.get(AssistantPaths)
    return AssistantPaths()


def files_config() -> FilesConfig:
    """The registered limits, or the defaults when the app configured none."""
    registry = service_registry()
    if registry.has(AssistantConfig):
        return registry.get(AssistantConfig).files
    return FilesConfig()
