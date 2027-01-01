"""An app can serve the assistant below a path and with role names of its own."""

from collections.abc import Iterator

import httpx2
import pytest
from fastapi import FastAPI
from pydantic_ai.conversation_store import InMemoryConversationStore

from appkit_assistant.backend.services.mcp_auth_service import mcp_oauth_redirect_uri
from appkit_assistant.configuration import AssistantPaths, FilesConfig
from appkit_assistant.files.api import create_files_router
from appkit_assistant.files.blob_store import DatabaseBlobStore
from appkit_assistant.files.index import FileIndex
from appkit_assistant.files.service import FileService
from appkit_assistant.roles import ASSISTANT_USER_ROLE
from appkit_assistant.setup import create_assistant_router
from appkit_assistant.ui import assistant_chat
from appkit_auth.fastapi import require_session
from appkit_auth.users import User
from appkit_commons.configuration.configuration import ReflexConfig
from appkit_commons.registry import service_registry


@pytest.fixture(autouse=True)
def _restore_registry() -> Iterator[None]:
    saved = service_registry().snapshot()
    yield
    service_registry().restore(saved)


@pytest.fixture
def below_a_path() -> None:
    service_registry().register(
        AssistantPaths(
            api="/tools/api/assistant", mcp_callback="/tools/assistant/mcp/callback"
        )
    )


@pytest.mark.usefixtures("below_a_path")
def test_the_chat_calls_the_routes_of_its_app() -> None:
    chat = str(assistant_chat().render())

    assert "/tools/api/assistant/chat" in chat
    assert "/tools/api/assistant/files" in chat


@pytest.mark.usefixtures("below_a_path")
def test_mcp_servers_send_users_back_to_the_app() -> None:
    service_registry().register(
        ReflexConfig(deploy_url="https://x.test", frontend_port=443)
    )

    assert mcp_oauth_redirect_uri() == "https://x.test/tools/assistant/mcp/callback"


def test_a_port_in_the_address_is_not_added_twice() -> None:
    service_registry().register(
        ReflexConfig(deploy_url="http://localhost:8080", frontend_port=8080)
    )

    assert mcp_oauth_redirect_uri() == "http://localhost:8080/assistant/mcp/callback"


def test_the_router_gets_its_prefix_from_the_app() -> None:
    app = FastAPI()
    app.include_router(
        create_assistant_router(
            store=InMemoryConversationStore(), prefix="/tools/assistant"
        )
    )

    paths = app.openapi()["paths"]

    assert "/tools/assistant/files/{file_id}" in paths
    assert "/tools/assistant/chat/agent/{agent_id}/run" in paths
    assert all(path.startswith("/tools/assistant/") for path in paths)


async def test_the_routes_follow_a_new_name_of_a_role(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ASSISTANT_USER_ROLE, "name", "tools_assistant")
    files = FileService(FilesConfig(), DatabaseBlobStore(), FileIndex())
    app = FastAPI()
    app.include_router(create_files_router(files))
    user = User(id=1, name="Ann", is_verified=True, roles=["assistant"])
    app.dependency_overrides[require_session] = lambda: user

    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=app), base_url="http://t"
    ) as client:
        response = await client.get(f"/api/assistant/files/{'0' * 32}")

    assert response.status_code == 403
