"""The administrator's view of all files."""

from collections.abc import Iterator
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from _assistant_test_support import make_files
from sqlalchemy import update

from appkit_auth.users import UserNotFoundError
from appkit_commons.database.session import get_asyncdb_session
from appkit_copilotkit_assistant.files.entities import FileEntity
from appkit_copilotkit_assistant.state import FilesAdminState, files_admin
from appkit_copilotkit_assistant.state.files_admin import readable_size
from appkit_copilotkit_assistant.ui import files_admin_table
from appkit_user.authentication.access import is_admin_state

pytestmark = pytest.mark.usefixtures("database", "service")


@pytest.fixture
def service(monkeypatch: pytest.MonkeyPatch) -> None:
    class Users:
        async def get(self, user_id: int) -> SimpleNamespace:
            if user_id == 9:
                raise UserNotFoundError(user_id)
            return SimpleNamespace(name="Alice", email="")

    monkeypatch.setattr(files_admin, "get_user_service", Users)
    monkeypatch.setattr(files_admin, "assistant_files", make_files)


@pytest.fixture
def admin() -> Iterator[None]:
    target = "appkit_user.authentication.decorators._denial"
    with patch(target, AsyncMock(return_value=(False, None))):
        yield


def handler(name: str):  # noqa: ANN201
    return FilesAdminState.event_handlers[name].fn


async def loaded() -> FilesAdminState:
    state = FilesAdminState(_reflex_internal_init=True)
    async for _ in handler("load")(state):
        pass
    return state


@pytest.mark.usefixtures("admin")
async def test_files_are_listed_found_and_deleted() -> None:
    files = make_files()
    await files.upload(1, "thread-1", "Bericht.txt", b"x" * 2048)
    await files.upload(9, "thread-2", "notes.md", b"y")
    state = await loaded()
    assert [(f.name, f.user) for f in state.files] == [
        ("notes.md", "Gelöscht (9)"),
        ("Bericht.txt", "Alice"),
    ]
    assert state.summary == "2 Dateien, 2,0 KB"
    assert not state.loading

    await handler("set_search")(state, " alice")
    [shown] = state.shown_files
    await handler("delete_file")(state, shown.file_id)
    assert [f.name for f in state.files] == ["notes.md"]
    toast = await handler("delete_file")(state, shown.file_id)
    assert "nicht gefunden" in str(toast)

    async with get_asyncdb_session() as session:
        await session.execute(
            update(FileEntity).values(expires_at=FileEntity.created_at)
        )
    await handler("delete_expired")(state)
    assert state.files == []


async def test_only_administrators_get_in() -> None:
    assert is_admin_state(FilesAdminState)
    denied = AsyncMock(return_value=(True, None))
    await make_files().upload(1, "thread-1", "a.txt", b"x")
    with patch("appkit_user.authentication.decorators._denial", denied):
        assert (await loaded()).files == []


def test_sizes_are_readable() -> None:
    sizes = [0, 1536, 5 * 1024**2, 3 * 1024**3]
    assert [readable_size(s) for s in sizes] == ["0 B", "1,5 KB", "5,0 MB", "3,0 GB"]


def test_the_table_renders() -> None:
    assert "Benutzer" in str(files_admin_table().render())
