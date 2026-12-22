"""Removing the files that old chats left at OpenAI."""

import httpx2
import pytest
from openai import AsyncOpenAI
from sqlalchemy import select

from appkit_assistant.backend.database.models import (
    AssistantAIModel,
    AssistantFileUpload,
)
from appkit_commons.database.session import get_asyncdb_session
from appkit_copilotkit_assistant.chat.models import ChatModel
from appkit_copilotkit_assistant.chat.providers import old_uploads
from appkit_copilotkit_assistant.chat.providers.old_uploads import (
    UploadsReport,
    delete_old_uploads,
)

pytestmark = pytest.mark.usefixtures("database")


@pytest.fixture
def deleted(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str]]:
    """(key, file id) of each delete request; ``gone`` and ``stuck`` fail."""
    calls: list[tuple[str, str]] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        file_id = request.url.path.rsplit("/", 1)[-1]
        calls.append((request.headers["authorization"], file_id))
        status = {"gone": 404, "stuck": 403}.get(file_id, 200)
        body = {"id": file_id, "object": "file", "deleted": status == 200}
        return httpx2.Response(status, json=body)

    def client(model: ChatModel) -> AsyncOpenAI:
        transport = httpx2.AsyncClient(transport=httpx2.MockTransport(answer))
        return AsyncOpenAI(api_key=model.api_key, http_client=transport)

    monkeypatch.setattr(old_uploads, "openai_client", client)
    return calls


async def add_uploads(**model_of_file: str) -> None:
    async with get_asyncdb_session() as session:
        for name in ("one", "two"):
            session.add(
                AssistantAIModel(
                    model_id=name,
                    text=name,
                    model=name,
                    processor_type="openai",
                    api_key=f"key-{name}",
                    active=False,
                )
            )
        for file_id, model_id in model_of_file.items():
            session.add(
                AssistantFileUpload(
                    filename="a.pdf",
                    openai_file_id=file_id,
                    vector_store_id="vs",
                    thread_id=1,
                    user_id=1,
                    ai_model=model_id,
                )
            )


async def remaining() -> set[str]:
    async with get_asyncdb_session() as session:
        rows = await session.scalars(select(AssistantFileUpload.openai_file_id))
        return set(rows.all())


async def test_each_file_is_deleted_in_its_own_account(
    deleted: list[tuple[str, str]],
) -> None:
    await add_uploads(a="one", b="two")
    assert await delete_old_uploads() == UploadsReport(deleted=2)
    assert set(deleted) == {("Bearer key-one", "a"), ("Bearer key-two", "b")}
    assert await remaining() == set()


async def test_a_file_that_is_gone_already_counts_as_deleted(
    deleted: list[tuple[str, str]],
) -> None:
    await add_uploads(gone="one")
    assert await delete_old_uploads() == UploadsReport(deleted=1)
    assert await remaining() == set()


async def test_files_that_cannot_be_deleted_stay_listed(
    deleted: list[tuple[str, str]],
) -> None:
    await add_uploads(stuck="one", lost="unknown-model", fine="one")
    assert await delete_old_uploads() == UploadsReport(deleted=1, failed=2)
    assert await remaining() == {"stuck", "lost"}


async def test_a_dry_run_deletes_nothing(deleted: list[tuple[str, str]]) -> None:
    await add_uploads(a="one", lost="unknown-model")
    assert await delete_old_uploads(dry_run=True) == UploadsReport(deleted=1, failed=1)
    assert deleted == []
    assert await remaining() == {"a", "lost"}
