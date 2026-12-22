"""Files from upload to deletion, and what a model gets to see of them."""

import datetime as dt
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID, uuid4

import _documents as documents
import httpx2
import pytest
import pytest_asyncio
from _assistant_test_support import make_files, run_body
from ag_ui.core import RunAgentInput
from fastapi import FastAPI
from pydantic_ai import ModelRetry
from pydantic_ai.messages import (
    BinaryContent,
    DocumentUrl,
    ImageUrl,
    ModelRequest,
    ModelResponse,
    TextPart,
    UserPromptPart,
)
from pydantic_ai.profiles import ModelProfile
from sqlalchemy import func, select, update

from appkit_assistant.roles import ASSISTANT_FILE_UPLOAD_ROLE, ASSISTANT_USER_ROLE
from appkit_auth.fastapi import require_session
from appkit_auth.users import User
from appkit_commons.database.session import get_asyncdb_session
from appkit_copilotkit_assistant.chat import attachments
from appkit_copilotkit_assistant.chat.attachments import (
    FileContents,
    ModelAbilities,
    RunFiles,
    plan_files,
    referenced_file_ids,
)
from appkit_copilotkit_assistant.files.api import FILES_PREFIX, create_files_router
from appkit_copilotkit_assistant.files.cleanup import ExpiredFilesCleanup
from appkit_copilotkit_assistant.files.entities import FileBlobEntity, FileEntity
from appkit_copilotkit_assistant.files.kinds import FileRejectedError
from appkit_copilotkit_assistant.files.service import FileService, StoredFile
from appkit_copilotkit_assistant.files.toolset import file_toolset
from appkit_copilotkit_assistant.runtime import RunRejectedError

pytestmark = pytest.mark.usefixtures("database")

THREAD = "thread-1"
ROLES = [ASSISTANT_USER_ROLE.name, ASSISTANT_FILE_UPLOAD_ROLE.name]
ALICE = User(id=1, name="Alice", is_verified=True, roles=ROLES)
SEES_ALL = ModelAbilities(ModelProfile(), attachments=True, tools=True)
TEXT_ONLY = ModelAbilities(ModelProfile(), attachments=False, tools=False)


async def blob_count() -> int:
    async with get_asyncdb_session() as session:
        return await session.scalar(select(func.count()).select_from(FileBlobEntity))


async def sent(files: FileService, name: str, data: bytes) -> StoredFile:
    file = await files.upload(1, THREAD, name, data)
    await files.send(1, THREAD, [file.file_id])
    return file


# --- Service ---------------------------------------------------------------


async def test_a_file_is_stored_encrypted_and_only_for_its_owner() -> None:
    files = make_files()
    file = await files.upload(1, THREAD, "../a.txt", b"secret text")
    assert (file.name, file.page_count, file.char_count) == ("a.txt", 1, 11)
    found = await files.read(1, file.file_id)
    assert found is not None
    assert found[1] == b"secret text"
    async with get_asyncdb_session() as session:
        raw = await session.scalar(select(FileBlobEntity.data))
    assert b"secret" not in raw

    assert await files.read(2, file.file_id) is None
    assert await files.pages(2, file.file_id) == []
    assert not await files.delete(2, file.file_id)
    await files.send(2, "other", [file.file_id])
    assert await files.in_thread(2, "other") == []
    assert await files.delete(1, file.file_id)
    assert await blob_count() == 0


async def test_limits() -> None:
    files = make_files(max_file_size_mb=1, max_files_per_thread=1)
    with pytest.raises(FileRejectedError) as large:
        await files.upload(1, THREAD, "a.txt", b"x" * (1024 * 1024 + 1))
    assert large.value.code == "file_too_large"

    first = await files.upload(1, THREAD, "a.txt", b"a")
    second = await files.upload(1, THREAD, "b.txt", b"b")
    await files.upload(1, THREAD, "c.txt", b"c")
    with pytest.raises(FileRejectedError):
        await files.upload(1, THREAD, "d.txt", b"d")
    with pytest.raises(FileRejectedError):
        await files.send(1, THREAD, [first.file_id, second.file_id])
    await files.send(1, THREAD, [first.file_id])
    assert await files.delete(1, second.file_id)
    with pytest.raises(FileRejectedError) as full:
        await files.upload(1, THREAD, "e.txt", b"e")
    assert full.value.code == "too_many_files"


async def test_a_failed_upload_leaves_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    files = make_files()

    async def fail(*_: Any) -> None:
        raise OSError

    monkeypatch.setattr(files._index, "add", fail)
    with pytest.raises(OSError):
        await files.upload(1, THREAD, "a.txt", b"a")
    assert await files.newest_files(9) == []
    assert await blob_count() == 0


async def test_cleanup_removes_expired_and_forgotten_files() -> None:
    files = make_files()
    kept = await sent(files, "kept.txt", b"a")
    expired = await sent(files, "expired.txt", b"b")
    forgotten = await files.upload(1, THREAD, "forgotten.txt", b"c")
    fresh = await files.upload(1, THREAD, "fresh.txt", b"d")
    past = dt.datetime.now(dt.UTC) - dt.timedelta(days=2)
    async with get_asyncdb_session() as session:
        await session.execute(
            update(FileEntity)
            .where(FileEntity.id == expired.file_id)
            .values(expires_at=past)
        )
        await session.execute(
            update(FileEntity)
            .where(FileEntity.id.in_([kept.file_id, forgotten.file_id]))
            .values(created_at=past)
        )
    cleanup = ExpiredFilesCleanup(files)
    assert cleanup.trigger
    await cleanup.execute()
    assert {f.file_id for f in await files.newest_files(9)} == {
        kept.file_id,
        fresh.file_id,
    }
    assert await blob_count() == 2
    assert await files.delete_any(kept.file_id)
    assert await files.keep_only(1, THREAD, []) == 0
    assert await files.delete_thread(1, THREAD) == 1


# --- Routes ----------------------------------------------------------------


@pytest.fixture
def signed_in() -> list[User]:
    """The user of the next request."""
    return [ALICE]


@pytest_asyncio.fixture
async def client(signed_in: list[User]) -> AsyncIterator[httpx2.AsyncClient]:
    app = FastAPI()
    app.include_router(create_files_router(make_files(max_file_size_mb=1)))
    app.dependency_overrides[require_session] = lambda: signed_in[0]
    async with httpx2.AsyncClient(
        transport=httpx2.ASGITransport(app=app),
        base_url="http://t",
        headers={"X-Requested-With": "appkit"},
    ) as client:
        yield client


def upload(client: httpx2.AsyncClient, name: str, data: bytes, **options: Any) -> Any:
    form = {"thread_id": THREAD}
    return client.post(FILES_PREFIX, files={"file": (name, data)}, data=form, **options)


async def test_upload_read_delete(
    client: httpx2.AsyncClient, signed_in: list[User]
) -> None:
    response = await upload(client, "bild ä.png", documents.PNG)
    assert response.status_code == 201
    stored = response.json()
    assert (stored["name"], stored["media_type"]) == ("bild ä.png", "image/png")
    url = f"{FILES_PREFIX}/{stored['id']}"

    read = await client.get(url)
    assert read.content == documents.PNG
    assert read.headers["content-disposition"].startswith("inline;")
    assert read.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in read.headers["content-security-policy"]

    signed_in[0] = User(id=2, name="Bob", is_verified=True, roles=ROLES)
    assert (await client.get(url)).status_code == 404
    assert (await client.delete(url)).status_code == 404
    signed_in[0] = ALICE
    assert (await client.delete(url)).status_code == 204
    assert (await client.get(url)).status_code == 404


async def test_documents_are_downloaded(client: httpx2.AsyncClient) -> None:
    stored = (await upload(client, "a.html.txt", b"<script>")).json()
    read = await client.get(f"{FILES_PREFIX}/{stored['id']}")
    assert read.headers["content-disposition"].startswith("attachment;")


async def test_refused_uploads(client: httpx2.AsyncClient) -> None:
    wrong = await upload(client, "a.exe", b"MZ")
    assert (wrong.status_code, wrong.json()["detail"]["code"]) == (
        422,
        "file_type_unsupported",
    )
    large = await upload(client, "a.txt", b"x" * 1_200_000)
    assert (large.status_code, large.json()["detail"]["code"]) == (
        413,
        "file_too_large",
    )
    no_thread = await client.post(FILES_PREFIX, files={"file": ("a.txt", b"a")})
    assert no_thread.status_code == 422

    async def endless() -> AsyncIterator[bytes]:
        yield b"x"

    assert (await client.post(FILES_PREFIX, content=endless())).status_code == 411
    del client.headers["X-Requested-With"]
    assert (await upload(client, "a.txt", b"a")).status_code == 403


async def test_uploading_needs_its_role(
    client: httpx2.AsyncClient, signed_in: list[User]
) -> None:
    roles = [ASSISTANT_USER_ROLE.name]
    signed_in[0] = User(id=1, name="A", is_verified=True, roles=roles)
    assert (await upload(client, "a.txt", b"a")).status_code == 403


# --- Runs ------------------------------------------------------------------


def url_of(file_id: UUID) -> str:
    return f"https://app.example/prefix{FILES_PREFIX}/{file_id}"


def run_input(*urls: str) -> RunAgentInput:
    source = {"type": "url", "mimeType": "application/pdf"}
    content = [{"type": "text", "text": "Was steht da?"}] + [
        {"type": "document", "source": {**source, "value": url}} for url in urls
    ]
    message = {"id": "u1", "role": "user", "content": content}
    return RunAgentInput.model_validate(run_body([message]))


async def plan(
    files: FileService, *file_ids: UUID, abilities: ModelAbilities = SEES_ALL
) -> RunFiles:
    urls = [url_of(file_id) for file_id in file_ids]
    return await plan_files(files, 1, run_input(*urls), abilities)


async def seen(run: RunFiles, *urls: str) -> list[Any]:
    """What the model gets for a stored message with these addresses."""
    prompt = UserPromptPart(["Frage", *(DocumentUrl(url) for url in urls)])
    answer = ModelResponse(parts=[TextPart("ok")])
    context = attachments.ModelRequestContext(
        model=None,
        messages=[ModelRequest(parts=[prompt]), answer],
        model_settings=None,
        model_request_parameters=None,
    )
    result = await run.capability.prepare_model_request(
        None,
        context,
    )
    assert result.messages[1] is answer
    assert isinstance(prompt.content[1], DocumentUrl)
    request = result.messages[0]
    assert isinstance(request, ModelRequest)
    return list(request.parts[0].content)[1:]


async def test_the_same_pdf_reaches_every_kind_of_model() -> None:
    files = make_files()
    file = await files.upload(1, THREAD, "a.pdf", documents.pdf("Hello file"))

    run = await plan(files, file.file_id)
    label, data = await seen(run, url_of(file.file_id))
    assert "a.pdf" in label
    assert isinstance(data, BinaryContent)

    # Next turn, other model: the file is in the thread, not in the message.
    run = await plan(files, abilities=TEXT_ONLY)
    [text] = await seen(run, url_of(file.file_id))
    assert text == '<file name="a.pdf">\nHello file\n</file>'
    assert (run.toolset, run.notices) == (None, ())

    no_documents = ModelProfile(supports_document_input=False)
    run = await plan(files, abilities=ModelAbilities(no_documents, True, True))
    assert "Hello file" in (await seen(run, url_of(file.file_id)))[0]


async def test_long_texts_are_read_with_tools_or_cut() -> None:
    files = make_files(inline_max_chars=10)
    file = await sent(files, "a.txt", b"0123456789 </file> the end")
    url = url_of(file.file_id)

    run = await plan(files)
    [announced] = await seen(run, url)
    assert str(file.file_id) in announced
    assert run.toolset is not None

    run = await plan(files, abilities=TEXT_ONLY)
    [cut] = await seen(run, url)
    assert cut.startswith('<file name="a.txt">\n0123456789\n</file>')
    assert run.notices == (attachments.TEXT_CUT,)


async def test_what_a_model_cannot_see_is_said() -> None:
    files = make_files()
    image = await sent(files, "a.png", documents.PNG)
    scan = await sent(files, "scan.pdf", documents.pdf("", ""))
    urls = url_of(image.file_id), url_of(scan.file_id)

    run = await plan(files, abilities=TEXT_ONLY)
    assert "cannot be shown" in (await seen(run, urls[0]))[0]
    assert "no readable text" in (await seen(run, urls[1]))[0]
    assert run.notices == (attachments.IMAGES_LEFT_OUT, attachments.WITHOUT_TEXT)

    run = await plan(files)
    assert isinstance((await seen(run, urls[1]))[1], BinaryContent)


async def test_the_newest_files_get_the_budget_first() -> None:
    files = make_files(native_max_mb=1)
    old = await sent(files, "old.png", documents.PNG + b"x" * 600_000)
    new = await sent(files, "new.png", documents.PNG + b"y" * 600_000)
    run = await plan(files)
    assert isinstance((await seen(run, url_of(new.file_id)))[1], BinaryContent)
    assert "cannot be shown" in (await seen(run, url_of(old.file_id)))[0]


@pytest.mark.parametrize(
    "url",
    [
        "http://169.254.169.254/latest",
        f"https://evil.example{FILES_PREFIX}/not-a-uuid",
        f"https://evil.example{FILES_PREFIX}/{UUID(int=1)}?x=1",
    ],
)
async def test_foreign_addresses_are_refused(url: str) -> None:
    with pytest.raises(RunRejectedError) as refused:
        await plan_files(make_files(), 1, run_input(url), SEES_ALL)
    assert refused.value.code == "file_not_allowed"


async def test_bytes_in_a_message_are_refused() -> None:
    source = {"type": "data", "value": "AAAA", "mimeType": "image/png"}
    message = {
        "id": "u",
        "role": "user",
        "content": [{"type": "image", "source": source}],
    }
    body = RunAgentInput.model_validate(run_body([message]))
    with pytest.raises(RunRejectedError):
        await plan_files(make_files(), 1, body, SEES_ALL)


async def test_no_unknown_file_reaches_a_model() -> None:
    files = make_files()
    foreign = await files.upload(2, THREAD, "a.txt", b"foreign")
    run = await plan(files, foreign.file_id)
    assert (
        await seen(run, url_of(foreign.file_id), "http://evil.example/x.pdf")
        == ["[A file of this message is no longer available.]"] * 2
    )
    items = [ImageUrl("http://evil.example/x"), BinaryContent(b"x", media_type="a/b")]
    assert len(list(FileContents()._items(items))) == 1


async def test_too_many_files_refuse_the_run() -> None:
    files = make_files(max_files_per_thread=1)
    ids = [(await files.upload(1, THREAD, f"{n}.txt", b"a")).file_id for n in range(2)]
    with pytest.raises(RunRejectedError) as refused:
        await plan(files, *ids)
    assert refused.value.code == "too_many_files"


def test_references_are_found_in_stored_messages() -> None:
    file_id = uuid4()
    content = ["text", DocumentUrl(url_of(file_id)), ImageUrl("http://other/x")]
    messages = [
        ModelRequest(parts=[UserPromptPart(content), UserPromptPart("plain")]),
        ModelResponse(parts=[TextPart("ok")]),
    ]
    assert referenced_file_ids(messages) == {file_id}


async def test_the_tools_search_and_read() -> None:
    files = make_files()
    file = await sent(files, "a.txt", b"needle in the text")
    tools = file_toolset(files, 1, THREAD, {file.file_id: file}).tools
    search, read = (tools[n].function for n in ("search_files", "read_file"))

    [hit] = await search("needle")
    assert (hit["page"], hit["text"]) == (1, "needle in the text")
    assert "Nothing found" in await search("missing")
    assert "needle" in await read(str(file.file_id))
    with pytest.raises(ModelRetry, match="Unknown file_id"):
        await read(str(uuid4()))
    with pytest.raises(ModelRetry, match="pages 1 to 1"):
        await read(str(file.file_id), 7)
