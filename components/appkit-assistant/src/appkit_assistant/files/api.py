"""Routes to upload, read and delete one's own files."""

import logging
from typing import Annotated, Any, Final
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from starlette.datastructures import UploadFile

from appkit_assistant.files.kinds import FileRejectedError
from appkit_assistant.files.service import FileService
from appkit_assistant.roles import ASSISTANT_FILE_UPLOAD_ROLE, ASSISTANT_USER_ROLE
from appkit_auth.fastapi import require_role
from appkit_auth.users import User

logger = logging.getLogger(__name__)

FILES_PREFIX: Final = "/api/assistant/files"
_FORM_OVERHEAD: Final = 64 * 1024
_MAX_THREAD_ID_CHARS: Final = 255
_TOO_LARGE = {"code": "file_too_large", "message": "The file is too large"}
_CONTENT_HEADERS: Final = {
    "Cache-Control": "private, max-age=3600",
    "Content-Security-Policy": "default-src 'none'; sandbox",
    "X-Content-Type-Options": "nosniff",
}


def _same_site_only(request: Request) -> None:
    """A page of another site cannot set this header without our consent."""
    if "x-requested-with" not in request.headers:
        raise HTTPException(403, "Missing X-Requested-With header")


def create_files_router(files: FileService, *, prefix: str = FILES_PREFIX) -> APIRouter:
    # Not at import: an app may still give its roles other names.
    require_user = Depends(require_role(ASSISTANT_USER_ROLE.name))
    require_upload = Depends(require_role(ASSISTANT_FILE_UPLOAD_ROLE.name))
    router = APIRouter(prefix=prefix, tags=["assistant"])

    @router.post("", status_code=201, dependencies=[Depends(_same_site_only)])
    async def upload(
        request: Request,
        _: Annotated[User, require_user],
        user: Annotated[User, require_upload],
    ) -> dict[str, Any]:
        # Checked before the form is read, which writes it to disk.
        length = request.headers.get("content-length", "")
        if not length.isdecimal():
            raise HTTPException(411, "Missing Content-Length header")
        if int(length) > files.config.max_file_bytes + _FORM_OVERHEAD:
            raise HTTPException(413, _TOO_LARGE)
        async with request.form(max_files=1, max_fields=1) as form:
            file, thread_id = form.get("file"), form.get("thread_id")
            if (
                not isinstance(file, UploadFile)
                or not isinstance(thread_id, str)
                or not 0 < len(thread_id) <= _MAX_THREAD_ID_CHARS
            ):
                raise HTTPException(422, "Expected the fields file and thread_id")
            name, data = file.filename or "", await file.read()
        try:
            stored = await files.upload(user.user_id, thread_id, name, data)
        except FileRejectedError as exc:
            logger.info("Upload refused: user=%s code=%s", user.user_id, exc.code)
            raise HTTPException(422, {"code": exc.code, "message": str(exc)}) from exc
        return {
            "id": str(stored.file_id),
            "name": stored.name,
            "media_type": stored.media_type,
        }

    @router.get("/{file_id}")
    async def read(file_id: UUID, user: Annotated[User, require_user]) -> Response:
        found = await files.read(user.user_id, file_id)
        if found is None:
            raise HTTPException(404, "No such file")
        file, data = found
        shown = "inline" if file.is_image else "attachment"
        disposition = f"{shown}; filename*=UTF-8''{quote(file.name, safe='')}"
        return Response(
            data,
            media_type=file.media_type,
            headers={**_CONTENT_HEADERS, "Content-Disposition": disposition},
        )

    @router.delete(
        "/{file_id}", status_code=204, dependencies=[Depends(_same_site_only)]
    )
    async def delete(file_id: UUID, user: Annotated[User, require_user]) -> None:
        if not await files.delete(user.user_id, file_id):
            raise HTTPException(404, "No such file")

    return router
