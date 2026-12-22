"""The maintenance command."""

import logging
from pathlib import Path

import pytest

from appkit_copilotkit import configuration
from appkit_copilotkit.configuration import CopilotKitConfig
from appkit_copilotkit_assistant import cli, setup
from appkit_copilotkit_assistant.chat import old_threads
from appkit_copilotkit_assistant.chat.old_threads import MigrationReport
from appkit_copilotkit_assistant.chat.providers import old_uploads
from appkit_copilotkit_assistant.chat.providers.old_uploads import UploadsReport


def test_it_needs_a_project_folder(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.chdir(tmp_path)
    with caplog.at_level(logging.ERROR):
        assert cli.main(["reindex-files"]) == 1
    assert "project folder" in caplog.text


def test_reindex_reports_the_number_of_files(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    class Index:
        async def reindex(self) -> int:
            return 3

    monkeypatch.setattr(cli, "_configure", lambda: True)
    monkeypatch.setattr(setup, "file_index", lambda _config: Index())
    with caplog.at_level(logging.INFO):
        assert cli.main(["reindex-files"]) == 0
    assert "Reindexed 3 files" in caplog.text


@pytest.fixture
def stored_in(monkeypatch: pytest.MonkeyPatch) -> CopilotKitConfig:
    config = CopilotKitConfig(conversation_store="database")
    monkeypatch.setattr(cli, "_configure", lambda: True)
    monkeypatch.setattr(configuration, "copilotkit_config", lambda: config)
    return config


@pytest.mark.parametrize(("failed", "status"), [(0, 0), (2, 1)])
def test_migrate_reports_what_it_moved(
    stored_in: CopilotKitConfig,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    failed: int,
    status: int,
) -> None:
    async def run(_self: object, *, dry_run: bool) -> MigrationReport:
        assert dry_run
        return MigrationReport(moved=4, failed=failed)

    monkeypatch.setattr(old_threads.ThreadMigration, "run", run)
    with caplog.at_level(logging.INFO):
        assert cli.main(["migrate-threads", "--dry-run"]) == status
    assert "Would move: 4 threads" in caplog.text


def test_migrate_refuses_a_store_that_forgets(
    stored_in: CopilotKitConfig, caplog: pytest.LogCaptureFixture
) -> None:
    stored_in.conversation_store = "memory"
    assert cli.main(["migrate-threads"]) == 1
    assert "conversation_store" in caplog.text


def test_deleting_openai_files_reports_failures(
    stored_in: CopilotKitConfig,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def delete(*, dry_run: bool) -> UploadsReport:
        assert not dry_run
        return UploadsReport(deleted=3, failed=1)

    monkeypatch.setattr(old_uploads, "delete_old_uploads", delete)
    with caplog.at_level(logging.INFO):
        assert cli.main(["delete-openai-files"]) == 1
    assert "Deleted: 3 files, failed: 1" in caplog.text
