"""Scheduled removal of expired files."""

import logging
from typing import Any, ClassVar

from appkit_commons.scheduler import IntervalTrigger, ScheduledService, Trigger
from appkit_copilotkit_assistant.files.service import FileService

logger = logging.getLogger(__name__)


class ExpiredFilesCleanup(ScheduledService):
    """Deletes expired files and uploads that were never sent.

    It also continues the embedding of files that a restart interrupted.
    """

    job_id: ClassVar[str] = "assistant_files_cleanup"
    name: ClassVar[str] = "Delete expired files of the assistant"

    def __init__(self, files: FileService) -> None:
        self._files = files

    @property
    def trigger(self) -> Trigger:
        return IntervalTrigger(minutes=self._files.config.cleanup_interval_minutes)

    async def execute(self, *_: Any, **__: Any) -> None:
        deleted = await self._files.delete_expired()
        logger.info("Cleanup deleted %d expired files", deleted)
        self._files.embed_waiting()
