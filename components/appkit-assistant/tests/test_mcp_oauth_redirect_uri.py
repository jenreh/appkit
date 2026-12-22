"""Address that MCP servers send users back to after signing in."""

from unittest.mock import patch

import pytest

from appkit_assistant.backend.services.mcp_auth_service import mcp_oauth_redirect_uri
from appkit_commons.configuration.configuration import ReflexConfig

_AUTH = "appkit_assistant.backend.services.mcp_auth_service"


@pytest.mark.parametrize(
    ("deploy_url", "port", "prefix", "expected"),
    [
        ("https://x.test", 443, "", "https://x.test/assistant/mcp/callback"),
        ("http://h.test", 8080, "", "http://h.test:8080/assistant/mcp/callback"),
        ("https://x.test", 443, "/app", "https://x.test/app/assistant/mcp/callback"),
    ],
)
def test_redirect_uri_names_the_public_page(
    deploy_url: str, port: int, prefix: str, expected: str
) -> None:
    config = ReflexConfig(deploy_url=deploy_url, frontend_port=port)
    with (
        patch(f"{_AUTH}.service_registry") as registry,
        patch("appkit_auth.public_path.public_prefix", return_value=prefix),
    ):
        registry.return_value.get.return_value = config
        assert mcp_oauth_redirect_uri() == expected
