"""State management for file manager in assistant administration."""

import logging
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Any, Final

import reflex as rx
from pydantic import BaseModel

from appkit_assistant.backend.database.models import AssistantAIModel
from appkit_assistant.backend.database.repositories import (
    ai_model_repo,
    file_upload_repo,
    thread_repo,
)
from appkit_assistant.backend.services.file_cleanup_service import run_cleanup
from appkit_assistant.backend.services.openai_client_service import (
    OpenAIClientService,
)
from appkit_auth.users import UserNotFoundError
from appkit_auth.wiring import get_user_service
from appkit_commons.database.session import get_asyncdb_session
from appkit_user.authentication.access import admin_state
from appkit_user.authentication.decorators import requires_admin

logger = logging.getLogger(__name__)

# Toast messages
ERROR_LOAD_STORES: Final[str] = "Fehler beim Laden der Vector Stores."
ERROR_LOAD_FILES: Final[str] = "Fehler beim Laden der Dateien."
ERROR_FILE_NOT_FOUND: Final[str] = "Datei nicht gefunden."
ERROR_DELETE_FAILED: Final[str] = "Datei konnte nicht gelöscht werden."
ERROR_DELETE_GENERAL: Final[str] = "Fehler beim Löschen der Datei."
ERROR_LOAD_OPENAI_FILES: Final[str] = "Fehler beim Laden der OpenAI-Dateien."
ERROR_DELETE_OPENAI_FILE: Final[str] = "Fehler beim Löschen der OpenAI-Datei."
ERROR_OPENAI_NOT_CONFIGURED: Final[str] = "OpenAI API Key ist nicht konfiguriert."
ERROR_DELETE_VECTOR_STORE: Final[str] = "Fehler beim Löschen des Vector Stores."
INFO_VECTOR_STORE_EXPIRED: Final[str] = (
    "Vector Store ist abgelaufen und wurde bereinigt."
)
INFO_VECTOR_STORE_DELETED: Final[str] = "Vector Store wurde gelöscht."
INFO_CLEANUP_COMPLETED: Final[str] = "Bereinigung abgeschlossen."
ERROR_CLEANUP_FAILED: Final[str] = "Fehler bei der Bereinigung."

# File size constants
KB: Final[int] = 1024
MB: Final[int] = 1024 * 1024
GB: Final[int] = 1024 * 1024 * 1024


def format_file_size_for_display(size_bytes: int) -> tuple[float, str]:
    """Format file size to appropriate unit and return (formatted_value, suffix).

    Args:
        size_bytes: File size in bytes.

    Returns:
        Tuple of (formatted_value, suffix) e.g., (2.5, " MB")
    """
    if size_bytes >= GB:
        return (size_bytes / GB, " GB")
    if size_bytes >= MB:
        return (size_bytes / MB, " MB")
    if size_bytes >= KB:
        return (size_bytes / KB, " KB")
    return (float(size_bytes), " B")


def _format_unix_timestamp(timestamp: int | None) -> str:
    """Format a Unix timestamp to a human-readable date string.

    Args:
        timestamp: Unix timestamp in seconds, or None.

    Returns:
        Formatted date string or "-" if timestamp is None/invalid.
    """
    if timestamp is None:
        return "-"
    try:
        # Convert UTC timestamp to local time for display
        dt = datetime.fromtimestamp(timestamp, tz=UTC).astimezone()
        return dt.strftime("%d.%m.%Y %H:%M")
    except (ValueError, OSError, TypeError):
        return "-"


async def _user_display_name(user_id: int) -> str:
    """Name or email of a user, or a placeholder if the user is gone."""
    try:
        user = await get_user_service().get(user_id)
    except UserNotFoundError:
        return "Unbekannt"
    return user.name or user.email


class FileInfo(BaseModel):
    """Model for file information displayed in the table."""

    id: int
    filename: str
    created_at: str
    user_name: str
    file_size: int
    formatted_size: float
    size_suffix: str
    openai_file_id: str


class OpenAIFileInfo(BaseModel):
    """Model for OpenAI file information."""

    openai_id: str
    filename: str
    created_at: str
    expires_at: str
    purpose: str
    file_size: int
    formatted_size: float
    size_suffix: str


class VectorStoreInfo(BaseModel):
    """Model for vector store information."""

    store_id: str
    name: str


class CleanupStats(BaseModel):
    """Model for cleanup progress statistics."""

    status: str = "idle"  # idle, starting, checking, deleting, completed, error
    vector_stores_checked: int = 0
    vector_stores_expired: int = 0
    vector_stores_deleted: int = 0
    files_found: int = 0
    files_deleted: int = 0
    threads_updated: int = 0
    current_vector_store: str | None = None
    total_vector_stores: int = 0
    error: str | None = None


@admin_state
class FileManagerState(rx.State):
    """State class for managing uploaded files in vector stores.

    Supports multiple subscriptions (API keys / base URLs) by letting
    the admin select an AI model.  All OpenAI operations use the
    credentials of the currently selected model.
    """

    # Model / subscription selection
    file_models: list[AssistantAIModel] = []
    selected_file_model_id: str = ""
    active_tab: str = "vector_stores"

    vector_stores: list[VectorStoreInfo] = []
    selected_vector_store_id: str = ""
    selected_vector_store_name: str = ""
    files: list[FileInfo] = []
    openai_files: list[OpenAIFileInfo] = []
    loading: bool = False
    deleting_file_id: int | None = None
    deleting_openai_file_id: str | None = None
    deleting_vector_store_id: str | None = None

    # Cleanup state
    cleanup_modal_open: bool = False
    cleanup_running: bool = False
    cleanup_stats: CleanupStats = CleanupStats()

    # ------------------------------------------------------------------
    # Computed properties
    # ------------------------------------------------------------------

    @rx.var(cache=True)
    def file_model_options(self) -> list[dict[str, str]]:
        """Options for the model select dropdown."""
        return [{"value": m.model_id, "label": m.text} for m in self.file_models]

    @rx.var(cache=True)
    def has_file_models(self) -> bool:
        """Whether any models with attachment support exist."""
        return len(self.file_models) > 0

    @rx.var(cache=True)
    def selected_file_model_name(self) -> str:
        """Display name of the currently selected model."""
        for m in self.file_models:
            if m.model_id == self.selected_file_model_id:
                return m.text
        return ""

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    async def _get_client(self):
        """Get an AsyncOpenAI client for the currently selected model."""
        if not self.selected_file_model_id:
            return None
        return await OpenAIClientService.create_client_for_model(
            self.selected_file_model_id,
        )

    def _get_file_by_id(self, file_id: int) -> FileInfo | None:
        """Get a file by ID from the current files list."""
        return next((f for f in self.files if f.id == file_id), None)

    def _get_openai_file_by_id(self, openai_id: str) -> OpenAIFileInfo | None:
        """Get an OpenAI file by ID from the current OpenAI files list."""
        return next(
            (f for f in self.openai_files if f.openai_id == openai_id),
            None,
        )

    # ------------------------------------------------------------------
    # Model loading
    # ------------------------------------------------------------------

    @requires_admin
    async def load_file_models(self) -> AsyncGenerator[Any, Any]:
        """Load AI models that support file attachments."""
        try:
            async with get_asyncdb_session() as session:
                models = await ai_model_repo.find_all_with_attachments(
                    session,
                )
                session.expunge_all()
            self.file_models = list(models)

            # Auto-select first model if nothing selected yet
            if not self.selected_file_model_id and self.file_models:
                self.selected_file_model_id = self.file_models[0].model_id
                yield FileManagerState.load_vector_stores
        except Exception as e:
            logger.error("Failed to load file models: %s", e)

    @rx.event
    @requires_admin
    async def set_selected_file_model(self, model_id: str) -> AsyncGenerator[Any, Any]:
        """Select a model (subscription) and reload active tab."""
        self.selected_file_model_id = model_id
        self.selected_vector_store_id = ""
        self.selected_vector_store_name = ""
        self.files = []
        self.openai_files = []
        if self.active_tab == "openai_files":
            yield FileManagerState.load_openai_files
        else:
            yield FileManagerState.load_vector_stores

    @requires_admin
    async def on_tab_change(self, tab_value: str) -> AsyncGenerator[Any, Any]:
        """Handle tab change events."""
        self.active_tab = tab_value
        if tab_value == "openai_files":
            yield FileManagerState.load_openai_files
        else:
            yield FileManagerState.load_vector_stores

    @requires_admin
    async def load_vector_stores(self) -> AsyncGenerator[Any, Any]:
        """Load vector stores for the currently selected model."""
        if not self.selected_file_model_id:
            self.vector_stores = []
            return

        self.loading = True
        yield
        try:
            async with get_asyncdb_session() as session:
                stores = await file_upload_repo.find_unique_vector_stores_by_ai_model(
                    session, self.selected_file_model_id
                )
                self.vector_stores = [
                    VectorStoreInfo(store_id=store_id, name=name)
                    for store_id, name in stores
                ]

            logger.debug("Loaded %d vector stores", len(self.vector_stores))

            # If no vector stores exist, clear selection and files
            if not self.vector_stores:
                self.selected_vector_store_id = ""
                self.selected_vector_store_name = ""
                self.files = []
                return

            # Check if currently selected store still exists
            store_ids = {s.store_id for s in self.vector_stores}
            if self.selected_vector_store_id and (
                self.selected_vector_store_id not in store_ids
            ):
                # Selected store no longer exists, clear it
                self.selected_vector_store_id = ""
                self.selected_vector_store_name = ""
                self.files = []

        except Exception as e:
            logger.error("Failed to load vector stores: %s", e)
            yield rx.toast.error(
                ERROR_LOAD_STORES,
                position="top-right",
            )
        finally:
            self.loading = False

    @requires_admin
    async def delete_vector_store(self, store_id: str) -> AsyncGenerator[Any, Any]:
        """Delete a vector store and all its associated files.

        Uses the credentials of the currently selected model.

        Args:
            store_id: The ID of the vector store to delete.
        """
        self.deleting_vector_store_id = store_id
        yield
        try:
            client = await self._get_client()
            if not client:
                yield rx.toast.error(
                    ERROR_OPENAI_NOT_CONFIGURED,
                    position="top-right",
                )
                return

            # Get files from DB to know which OpenAI files to delete
            async with get_asyncdb_session() as session:
                files = await file_upload_repo.find_by_vector_store(session, store_id)
                openai_file_ids = [f.openai_file_id for f in files]

                # Delete vector store from OpenAI
                try:
                    await client.vector_stores.delete(vector_store_id=store_id)
                    logger.info("Deleted vector store from OpenAI: %s", store_id)
                except Exception as e:
                    error_msg = str(e).lower()
                    if "not found" not in error_msg and "404" not in error_msg:
                        logger.error(
                            "Failed to delete vector store %s from OpenAI: %s",
                            store_id,
                            e,
                        )

                # Delete files from OpenAI
                for file_id in openai_file_ids:
                    try:
                        await client.files.delete(file_id=file_id)
                        logger.debug("Deleted file from OpenAI: %s", file_id)
                    except Exception as e:
                        logger.warning(
                            "Failed to delete file %s from OpenAI: %s",
                            file_id,
                            e,
                        )

                # Delete records from database
                await file_upload_repo.delete_by_vector_store(session, store_id)

                # Clear vector_store_id from any threads referencing this store
                threads_updated = await thread_repo.clear_vector_store_id(
                    session, store_id
                )

                await session.commit()
                logger.info(
                    "Deleted %d files and cleared %d threads for vector store %s",
                    len(files),
                    threads_updated,
                    store_id,
                )

            # Reset selection if this was the selected store
            if self.selected_vector_store_id == store_id:
                self.selected_vector_store_id = ""
                self.selected_vector_store_name = ""
                self.files = []

            # Remove from local list
            self.vector_stores = [
                s for s in self.vector_stores if s.store_id != store_id
            ]

            yield rx.toast.success(
                INFO_VECTOR_STORE_DELETED,
                position="top-right",
            )

        except Exception as e:
            logger.error("Failed to delete vector store %s: %s", store_id, e)
            yield rx.toast.error(
                ERROR_DELETE_VECTOR_STORE,
                position="top-right",
            )
        finally:
            self.deleting_vector_store_id = None

    @requires_admin
    async def select_vector_store(
        self, store_id: str, store_name: str = ""
    ) -> AsyncGenerator[Any, Any]:
        """Select a vector store and load its files.

        Validates that the vector store exists in OpenAI. If expired/deleted,
        cleans up the database records and associated OpenAI files.
        """
        self.loading = True
        yield
        try:
            # First validate the vector store exists and is not expired
            client = await self._get_client()
            if client:
                try:
                    vector_store = await client.vector_stores.retrieve(store_id)
                    if vector_store.status == "expired":
                        logger.info(
                            "Vector store %s has expired, cleaning up",
                            store_id,
                        )
                        async for event in self._cleanup_expired_vector_store(store_id):
                            yield event
                        return
                    logger.debug("Vector store %s exists in OpenAI", store_id)
                except Exception as e:
                    error_msg = str(e).lower()
                    if "not found" in error_msg or "404" in error_msg:
                        logger.info(
                            "Vector store %s not found, cleaning up",
                            store_id,
                        )
                        async for event in self._cleanup_expired_vector_store(store_id):
                            yield event
                        return
                    logger.warning(
                        "Error checking vector store %s: %s",
                        store_id,
                        e,
                    )

            self.selected_vector_store_id = store_id
            self.selected_vector_store_name = store_name
            async for event in self.load_files():
                yield event
        finally:
            self.loading = False

    async def _cleanup_expired_vector_store(
        self, store_id: str
    ) -> AsyncGenerator[Any, Any]:
        """Clean up an expired vector store: delete OpenAI files, store, and DB."""
        try:
            async with get_asyncdb_session() as session:
                files = await file_upload_repo.find_by_vector_store(session, store_id)
                openai_file_ids = [f.openai_file_id for f in files]

                # Delete files and vector store from OpenAI
                client = await self._get_client()
                if client:
                    for file_id in openai_file_ids:
                        try:
                            await client.files.delete(file_id=file_id)
                            logger.debug(
                                "Deleted expired file from OpenAI: %s",
                                file_id,
                            )
                        except Exception as e:
                            logger.warning(
                                "Failed to delete file %s from OpenAI: %s",
                                file_id,
                                e,
                            )

                    try:
                        await client.vector_stores.delete(
                            vector_store_id=store_id,
                        )
                        logger.info(
                            "Deleted expired vector store from OpenAI: %s",
                            store_id,
                        )
                    except Exception as e:
                        logger.warning(
                            "Failed to delete vector store %s from OpenAI "
                            "(may already be deleted): %s",
                            store_id,
                            e,
                        )

                # Delete records from database
                await file_upload_repo.delete_by_vector_store(session, store_id)

                # Clear vector_store_id from any threads referencing this store
                threads_updated = await thread_repo.clear_vector_store_id(
                    session, store_id
                )

                await session.commit()
                logger.info(
                    "Cleaned up %d files and %d threads for expired vector store %s",
                    len(files),
                    threads_updated,
                    store_id,
                )

            # Reset selection and reload
            self.selected_vector_store_id = ""
            self.selected_vector_store_name = ""
            yield rx.toast.info(
                INFO_VECTOR_STORE_EXPIRED,
                position="top-right",
            )
            yield FileManagerState.load_vector_stores

        except Exception as e:
            logger.error("Failed to cleanup expired vector store %s: %s", store_id, e)
            yield rx.toast.error(
                "Fehler beim Bereinigen des abgelaufenen Vector Stores.",
                position="top-right",
            )

    @requires_admin
    async def load_files(self) -> AsyncGenerator[Any, Any]:
        """Load files for the selected vector store."""
        if not self.selected_vector_store_id:
            self.files = []
            return

        self.loading = True
        yield
        try:
            # Cache for user names to avoid repeated queries
            user_cache: dict[int, str] = {}

            async with get_asyncdb_session() as session:
                file_uploads = await file_upload_repo.find_by_vector_store(
                    session, self.selected_vector_store_id
                )

                files_list = []
                for upload in file_uploads:
                    # Get user name from cache or database
                    if upload.user_id not in user_cache:
                        user_cache[upload.user_id] = await _user_display_name(
                            upload.user_id
                        )

                    # Format file size for display
                    formatted_size, size_suffix = format_file_size_for_display(
                        upload.file_size
                    )

                    files_list.append(
                        FileInfo(
                            id=upload.id,
                            filename=upload.filename,
                            created_at=upload.created_at.strftime("%d.%m.%Y %H:%M"),
                            user_name=user_cache[upload.user_id],
                            file_size=upload.file_size,
                            formatted_size=formatted_size,
                            size_suffix=size_suffix,
                            openai_file_id=upload.openai_file_id,
                        )
                    )

                self.files = files_list

            logger.debug(
                "Loaded %d files for vector store %s",
                len(self.files),
                self.selected_vector_store_id,
            )

        except Exception as e:
            logger.error("Failed to load files: %s", e)
            yield rx.toast.error(
                ERROR_LOAD_FILES,
                position="top-right",
            )
        finally:
            self.loading = False

    @requires_admin
    async def load_openai_files(self) -> AsyncGenerator[Any, Any]:
        """Load files directly from OpenAI API for current subscription."""
        self.loading = True
        yield
        try:
            client = await self._get_client()
            if not client:
                yield rx.toast.error(
                    ERROR_OPENAI_NOT_CONFIGURED,
                    position="top-right",
                )
                return

            # Fetch files from OpenAI
            response = await client.files.list()
            openai_files_list = []

            for file in response.data:
                # Format file size for display (OpenAI uses 'bytes' attribute)
                formatted_size, size_suffix = format_file_size_for_display(file.bytes)

                # Convert Unix timestamp to formatted date
                created_at = _format_unix_timestamp(file.created_at)
                expires_at = _format_unix_timestamp(getattr(file, "expires_at", None))

                openai_files_list.append(
                    OpenAIFileInfo(
                        openai_id=file.id,
                        filename=file.filename,
                        created_at=created_at,
                        expires_at=expires_at,
                        purpose=file.purpose or "-",
                        file_size=file.bytes,
                        formatted_size=formatted_size,
                        size_suffix=size_suffix,
                    )
                )

            self.openai_files = openai_files_list
            logger.debug("Loaded %d files from OpenAI", len(self.openai_files))

        except Exception as e:
            logger.error("Failed to load OpenAI files: %s", e)
            yield rx.toast.error(
                ERROR_LOAD_OPENAI_FILES,
                position="top-right",
            )
        finally:
            self.loading = False

    @requires_admin
    async def delete_file(self, file_id: int) -> AsyncGenerator[Any, Any]:
        """Delete a file from OpenAI and the database."""
        self.deleting_file_id = file_id
        yield

        try:
            # Find the file to get OpenAI file ID
            file_info = self._get_file_by_id(file_id)
            if not file_info:
                yield rx.toast.error(
                    ERROR_FILE_NOT_FOUND,
                    position="top-right",
                )
                return

            openai_file_id = file_info.openai_file_id
            filename = file_info.filename

            # Delete from OpenAI
            try:
                client = await self._get_client()
                if client:
                    await client.files.delete(file_id=openai_file_id)
                    logger.debug("Deleted OpenAI file: %s", openai_file_id)
                else:
                    logger.warning(
                        "No client for selected model, skipping OpenAI deletion"
                    )
            except Exception as e:
                logger.warning(
                    "Failed to delete file from OpenAI %s: %s",
                    openai_file_id,
                    e,
                )
                # Continue with DB deletion even if OpenAI deletion fails

            # Delete from database
            async with get_asyncdb_session() as session:
                deleted = await file_upload_repo.delete_file(session, file_id)
                if deleted:
                    await session.commit()
                    logger.debug("Deleted file record: %s", file_id)
                else:
                    yield rx.toast.error(
                        ERROR_DELETE_FAILED,
                        position="top-right",
                    )
                    return

            yield rx.toast.success(
                f"Datei '{filename}' wurde gelöscht.",
                position="top-right",
            )

            # Reload files
            yield FileManagerState.load_files

            # Check if vector store is now empty and reload stores
            if not self.files:
                self.selected_vector_store_id = ""
                yield FileManagerState.load_vector_stores

        except Exception as e:
            logger.error("Failed to delete file %d: %s", file_id, e)
            yield rx.toast.error(
                ERROR_DELETE_GENERAL,
                position="top-right",
            )
        finally:
            self.deleting_file_id = None

    @requires_admin
    async def delete_openai_file(self, openai_id: str) -> AsyncGenerator[Any, Any]:
        """Delete a file directly from OpenAI API."""
        self.deleting_openai_file_id = openai_id
        yield

        try:
            file_info = self._get_openai_file_by_id(openai_id)
            if not file_info:
                yield rx.toast.error(
                    ERROR_FILE_NOT_FOUND,
                    position="top-right",
                )
                return

            filename = file_info.filename

            client = await self._get_client()
            if not client:
                yield rx.toast.error(
                    ERROR_OPENAI_NOT_CONFIGURED,
                    position="top-right",
                )
                return

            await client.files.delete(file_id=openai_id)
            logger.debug("Deleted OpenAI file: %s", openai_id)

            yield rx.toast.success(
                f"Datei '{filename}' wurde von OpenAI gelöscht.",
                position="top-right",
            )

            # Reload OpenAI files
            yield FileManagerState.load_openai_files

        except Exception as e:
            logger.error("Failed to delete OpenAI file %s: %s", openai_id, e)
            yield rx.toast.error(
                ERROR_DELETE_OPENAI_FILE,
                position="top-right",
            )
        finally:
            self.deleting_openai_file_id = None

    def open_cleanup_modal(self) -> None:
        """Open the cleanup modal and reset stats."""
        self.cleanup_stats = CleanupStats()
        self.cleanup_modal_open = True

    def close_cleanup_modal(self) -> None:
        """Close the cleanup modal."""
        self.cleanup_modal_open = False

    @rx.event
    def set_cleanup_modal_open(self, is_open: bool) -> None:
        """Set the cleanup modal open state.

        Used by on_open_change handler which receives a boolean.
        """
        self.cleanup_modal_open = is_open

    @rx.event(background=True)
    @requires_admin
    async def start_cleanup(self) -> AsyncGenerator[Any, Any]:
        """Start the cleanup process and track progress.

        This is a background task that iterates through the run_cleanup()
        async generator and updates the cleanup_stats for each progress update.
        """
        async with self:
            self.cleanup_running = True
            self.cleanup_stats = CleanupStats(status="starting")

        try:
            async for stats in run_cleanup(
                ai_model=self.selected_file_model_id,
            ):
                async with self:
                    self.cleanup_stats = CleanupStats(
                        status=stats.get("status", "checking"),
                        vector_stores_checked=stats.get("vector_stores_checked", 0),
                        vector_stores_expired=stats.get("vector_stores_expired", 0),
                        vector_stores_deleted=stats.get("vector_stores_deleted", 0),
                        files_found=stats.get("files_found", 0),
                        files_deleted=stats.get("files_deleted", 0),
                        threads_updated=stats.get("threads_updated", 0),
                        current_vector_store=stats.get("current_vector_store"),
                        total_vector_stores=stats.get("total_vector_stores", 0),
                        error=stats.get("error"),
                    )

            async with self:
                self.cleanup_running = False
                if self.cleanup_stats.status == "completed":
                    yield rx.toast.success(
                        INFO_CLEANUP_COMPLETED,
                        position="top-right",
                    )
                    # Reload vector stores to reflect changes
                    yield FileManagerState.load_vector_stores

        except Exception as e:
            logger.error("Cleanup failed: %s", e)
            async with self:
                self.cleanup_running = False
                self.cleanup_stats = CleanupStats(
                    status="error",
                    error=str(e),
                )
            yield rx.toast.error(
                ERROR_CLEANUP_FAILED,
                position="top-right",
            )
