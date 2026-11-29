"""Tests for the `appkit-user` command line.

The commands run in a fresh interpreter inside an empty project folder, because
that is how an app calls them: nothing is configured or registered yet.
"""

import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest
from cryptography.fernet import Fernet
from dotenv import dotenv_values
from sqlalchemy import create_engine

from appkit_commons.registry import service_registry
from appkit_commons.testing import TEST_PASSWORD
from appkit_user import cli
from appkit_user.authentication.backend.database import UserEntity, schema
from appkit_user.authentication.backend.services import admin_bootstrap

CONFIG = """\
profile: default
app:
  version: 1.0.0
  name: test
  logging: logging.yaml
  database:
    type: sqlite
    url: sqlite+aiosqlite:///{database}
"""


def _run(project: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = {
        name: value
        for name, value in os.environ.items()
        if not name.lower().startswith(("mn-", "mn_", "app_"))
        and name not in ("PROFILES", "SECRET_PROVIDER")
    }
    return subprocess.run(  # noqa: S603
        [sys.executable, "-m", "appkit_user.cli", *args],
        cwd=project,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


@pytest.fixture
def empty_project(tmp_path: Path) -> Path:
    """A configured project folder whose database has no tables yet."""
    (tmp_path / "configuration").mkdir()
    (tmp_path / "configuration" / "config.yaml").write_text(
        CONFIG.format(database=(tmp_path / "app.db").as_posix())
    )
    return tmp_path


@pytest.fixture
def project(empty_project: Path) -> Path:
    engine = create_engine(f"sqlite:///{empty_project / 'app.db'}")
    UserEntity.metadata.create_all(engine)
    engine.dispose()
    return empty_project


def test_init_db_key_writes_the_env_file_of_the_current_folder(
    tmp_path: Path,
) -> None:
    result = _run(tmp_path, "init-db-key")

    assert result.returncode == 0, result.stderr
    Fernet(dotenv_values(tmp_path / ".env")["mn-db-encryption-key"])


def test_init_db_key_accepts_another_env_file(tmp_path: Path) -> None:
    result = _run(tmp_path, "init-db-key", "--env-file", "other.env")

    assert result.returncode == 0, result.stderr
    assert (tmp_path / "other.env").exists()
    assert not (tmp_path / ".env").exists()


def test_bootstrap_admin_reads_the_project_configuration(project: Path) -> None:
    (project / ".env").write_text(
        f"mn-admin-email=root@example.com\nmn-admin-password={TEST_PASSWORD}\n"
    )

    result = _run(project, "bootstrap-admin")

    assert result.returncode == 0, result.stderr
    with sqlite3.connect(project / "app.db") as database:
        rows = database.execute("SELECT email, is_admin FROM auth_users").fetchall()
    assert rows == [("root@example.com", 1)]
    assert TEST_PASSWORD not in result.stdout + result.stderr


def test_bootstrap_admin_fails_on_a_weak_password(project: Path) -> None:
    (project / ".env").write_text(
        "mn-admin-email=root@example.com\nmn-admin-password=too-weak\n"
    )

    result = _run(project, "bootstrap-admin")

    assert result.returncode == 1
    assert "mn-admin-password" in result.stderr
    assert "too-weak" not in result.stdout + result.stderr


def test_bootstrap_admin_needs_the_configuration_folder(tmp_path: Path) -> None:
    result = _run(tmp_path, "bootstrap-admin")

    assert result.returncode == 1
    assert "configuration/config.yaml" in result.stderr


def test_init_db_then_bootstrap_admin_sets_up_an_empty_database(
    empty_project: Path,
) -> None:
    (empty_project / ".env").write_text(
        f"mn-admin-email=root@example.com\nmn-admin-password={TEST_PASSWORD}\n"
    )

    for command in ("init-db", "init-db", "bootstrap-admin"):
        result = _run(empty_project, command)
        assert result.returncode == 0, result.stderr

    with sqlite3.connect(empty_project / "app.db") as database:
        rows = database.execute("SELECT email FROM auth_users").fetchall()
    assert rows == [("root@example.com",)]


def test_init_db_needs_the_configuration_folder(tmp_path: Path) -> None:
    result = _run(tmp_path, "init-db")

    assert result.returncode == 1
    assert "configuration/config.yaml" in result.stderr


def test_a_command_is_required(tmp_path: Path) -> None:
    result = _run(tmp_path)

    assert result.returncode == 2
    assert "command" in result.stderr


def _exit_code(*argv: str) -> object:
    with pytest.raises(SystemExit) as stop:
        cli.main(argv)
    return stop.value.code


def test_main_writes_the_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    assert _exit_code("init-db-key") == 0
    assert (tmp_path / ".env").exists()


@pytest.mark.parametrize(
    ("error", "code"),
    [(None, 0), (admin_bootstrap.BootstrapError("unusable"), 1)],
)
def test_main_configures_the_app_before_the_bootstrap(
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    error: Exception | None,
    code: int,
) -> None:
    calls: list[str] = []

    async def bootstrap() -> bool:
        calls.append("bootstrap")
        if error:
            raise error
        return True

    monkeypatch.chdir(project)
    monkeypatch.setattr(
        service_registry(), "configure", lambda *_, **__: calls.append("configure")
    )
    monkeypatch.setattr(admin_bootstrap, "bootstrap_admin", bootstrap)

    assert _exit_code("bootstrap-admin") == code
    assert calls == ["configure", "bootstrap"]


def test_main_reports_a_missing_configuration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)

    assert _exit_code("bootstrap-admin") == 1


def test_main_configures_the_app_before_creating_the_tables(
    project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []

    async def init() -> list[str]:
        calls.append("init")
        return []

    monkeypatch.chdir(project)
    monkeypatch.setattr(
        service_registry(), "configure", lambda *_, **__: calls.append("configure")
    )
    monkeypatch.setattr(schema, "init_user_database", init)

    assert _exit_code("init-db") == 0
    assert calls == ["configure", "init"]
