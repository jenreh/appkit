"""Run the extraction in a process that a hostile file cannot escape from."""

import asyncio
import json
import logging
import sys
from typing import Final

from appkit_copilotkit_assistant.files.kinds import FileKind, FileRejectedError
from appkit_copilotkit_assistant.files.pages import Page

logger = logging.getLogger(__name__)

_MODULE: Final = "appkit_copilotkit_assistant.files.extraction"
_MAX_PARALLEL: Final = 4
_slots = asyncio.Semaphore(_MAX_PARALLEL)


async def read_pages(
    kind: FileKind, data: bytes, *, max_chars: int, timeout_s: float
) -> list[Page]:
    """The text of a file as pages; an image has none.

    Raises:
        FileRejectedError: If the file is broken, locked or takes too long.
    """
    if kind.is_image:
        return []
    async with _slots:
        # No environment: it holds the app's secrets.
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-I",
            "-m",
            _MODULE,
            kind.name,
            str(max_chars),
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env={},
        )
        try:
            async with asyncio.timeout(timeout_s):
                output, _ = await process.communicate(data)
        except TimeoutError:
            raise FileRejectedError(
                "file_too_complex", "Reading the file took too long"
            ) from None
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
    if process.returncode != 0:
        logger.warning("Extraction of %s ended with %s", kind.name, process.returncode)
        raise FileRejectedError("file_unreadable", "The file cannot be read")
    answer = json.loads(output)
    if "error" in answer:
        raise FileRejectedError(answer["error"], "The file cannot be read")
    return [Page(*page) for page in answer["pages"]]
