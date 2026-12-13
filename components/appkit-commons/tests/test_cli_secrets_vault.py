"""`appkit-secrets` with the vault: login, masked list, import-env."""

import stat
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest
from typer.testing import CliRunner

from appkit_commons.cli import secrets_app, vault_commands
from appkit_commons.cli.secrets_app import app, mask, resolve_provider
from appkit_commons.configuration.secret_backends.appkit_vault import TokenCache
from appkit_commons.configuration.secret_backends.base import (
    SecretNotFoundError,
    SecretStoreError,
)

URL = "https://localhost:8443"


class MemoryStore:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.broken = False

    def _check(self) -> None:
        if self.broken:
            raise SecretStoreError("Not logged in, run `appkit-secrets login`.")

    def exists(self, name: str) -> bool:
        self._check()
        return name in self.values

    def get(self, name: str) -> str:
        self._check()
        if name not in self.values:
            raise SecretNotFoundError(name)
        return self.values[name]

    def set(self, name: str, value: str) -> None:
        self._check()
        if "_" in name:
            raise SecretStoreError("invalid name")
        self.values[name] = value

    def delete(self, name: str) -> None:
        del self.values[name]

    def list_names(self) -> list[str]:
        self._check()
        return sorted(self.values)


@pytest.fixture(autouse=True)
def environment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APPKIT_VAULT_CONFIG_DIR", str(tmp_path / "cache"))
    monkeypatch.setenv("APPKIT_VAULT_URL", URL)
    for name in (
        "SECRET_PROVIDER",
        "SECRET_NAMESPACE",
        "PROFILES",
        "APPKIT_VAULT_CA_BUNDLE",
        "AZURE_KEY_VAULT_URL",
        "AZURE_KEY_VAULT_CA_BUNDLE",
        "VAULT_ALLOWED_HOSTS",
    ):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> MemoryStore:
    memory = MemoryStore()
    opened: list[str | None] = []

    def fake_store(namespace: str | None) -> MemoryStore:
        opened.append(namespace)
        return memory

    monkeypatch.setattr(secrets_app, "create_appkit_vault_store", fake_store)
    memory.opened = opened  # type: ignore[attr-defined]
    return memory


def invoke(*args: str, **kwargs: Any) -> Any:
    return CliRunner().invoke(app, list(args), **kwargs)


class FakeVault:
    """The `/auth` endpoints of the vault."""

    def __init__(self) -> None:
        self.poll_errors: list[tuple[int, str]] = []
        self.calls: list[tuple[str, dict[str, str]]] = []
        self.urls: list[str] = []

    def client(self, url: str, ca_file: str | None = None) -> httpx.Client:
        self.urls.append(url)
        return httpx.Client(base_url=url, transport=httpx.MockTransport(self.handle))

    def handle(self, request: httpx.Request) -> httpx.Response:  # noqa: PLR0911
        path = request.url.path
        form = {k: v[0] for k, v in parse_qs(request.content.decode()).items()}
        self.calls.append((path, form))
        match path:
            case "/auth/device":
                return httpx.Response(
                    200,
                    json={
                        "device_code": "device-1",
                        "user_code": "ABCD-EFGH",
                        "verification_uri": "https://github.com/login/device",
                        "expires_in": 900,
                        "interval": 5,
                    },
                )
            case "/auth/token":
                if self.poll_errors:
                    status, error = self.poll_errors.pop(0)
                    return httpx.Response(
                        status,
                        json={"error": error, "error_description": f"{error}!"},
                    )
                return httpx.Response(
                    200,
                    json={
                        "access_token": "access",
                        "refresh_token": "refresh",
                        "expires_in": 3600,
                        "principal": "github:octocat",
                    },
                )
            case "/auth/whoami":
                return httpx.Response(200, json={"principal": "github:octocat"})
        return httpx.Response(200, json={})


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch) -> FakeVault:
    fake = FakeVault()
    fake.sleeps = []  # type: ignore[attr-defined]
    fake.opened = []  # type: ignore[attr-defined]
    monkeypatch.setattr(vault_commands, "vault_client", fake.client)
    monkeypatch.setattr(
        "appkit_commons.configuration.secret_backends.appkit_vault.vault_client",
        fake.client,
    )
    monkeypatch.setattr(vault_commands.time, "sleep", fake.sleeps.append)
    monkeypatch.setattr(vault_commands.webbrowser, "open", fake.opened.append)
    return fake


class TestLogin:
    def test_device_flow(self, server: FakeVault) -> None:
        server.poll_errors = [(400, "authorization_pending"), (400, "slow_down")]

        result = invoke("login")

        assert result.exit_code == 0, result.output
        assert "ABCD-EFGH" in result.output
        assert "only if you started" in result.output
        assert "Logged in as github:octocat" in result.output
        assert "refresh" not in result.output
        assert server.sleeps == [5, 5, 10]
        assert server.opened == ["https://github.com/login/device"]
        assert TokenCache().load(URL)["refresh_token"] == "refresh"

    def test_sends_no_provider_choice(self, server: FakeVault) -> None:
        assert invoke("login").exit_code == 0

        assert ("/auth/device", {}) in server.calls

    @pytest.mark.parametrize("flag", ["--microsoft", "--web", "--github"])
    def test_removed_flags(self, server: FakeVault, flag: str) -> None:
        assert invoke("login", flag).exit_code == 2

    def test_azure_provider_uses_azure_url(
        self, server: FakeVault, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv(
            "AZURE_KEY_VAULT_URL", "https://host.container.internal:8443"
        )

        result = invoke("--provider", "azure", "login")

        assert result.exit_code == 0, result.output
        assert server.urls == ["https://host.container.internal:8443"]
        assert TokenCache().load("https://host.container.internal:8443")

    def test_azure_provider_from_environment(
        self, server: FakeVault, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("SECRET_PROVIDER", "azure")
        monkeypatch.setenv("AZURE_KEY_VAULT_URL", "https://localhost:9443")

        assert invoke("login").exit_code == 0
        assert server.urls == ["https://localhost:9443"]

    def test_azure_provider_without_url(self, server: FakeVault) -> None:
        result = invoke("--provider", "azure", "login")

        assert result.exit_code == 1
        assert "AZURE_KEY_VAULT_URL" in result.output

    def test_azure_provider_with_real_key_vault(
        self, server: FakeVault, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("AZURE_KEY_VAULT_URL", "https://x.vault.azure.net")

        result = invoke("--provider", "azure", "login")

        assert result.exit_code == 1
        assert "az login" in result.output

    def test_denied(self, server: FakeVault) -> None:
        server.poll_errors = [(403, "access_denied")]

        result = invoke("login")

        assert result.exit_code == 1
        assert "access_denied!" in result.output
        assert TokenCache().load(URL) is None

    @pytest.mark.parametrize(
        ("url", "message"),
        [
            ("https://evil.example", "refusing"),
            ("https://x.vault.azure.net", "az login"),
            ("", "APPKIT_VAULT_URL"),
        ],
    )
    def test_wrong_url(self, server: FakeVault, url: str, message: str) -> None:
        result = invoke("login", "--vault-url", url)

        assert result.exit_code == 1
        assert message in result.output
        assert server.calls == []

    def test_vault_down(
        self, server: FakeVault, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        def refuse(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("refused")

        monkeypatch.setattr(server, "handle", refuse)

        result = invoke("login")

        assert result.exit_code == 1
        assert "Cannot reach" in result.output
        assert "Traceback" not in result.output

    def test_logout(self, server: FakeVault) -> None:
        invoke("login")

        result = invoke("logout")

        assert result.exit_code == 0, result.output
        assert ("/auth/revoke", {"token": "refresh"}) in server.calls
        assert TokenCache().load(URL) is None
        assert "Not logged in" in invoke("logout").output

    def test_whoami(self, server: FakeVault) -> None:
        missing = invoke("whoami")
        invoke("login")

        result = invoke("whoami")

        assert missing.exit_code == 1
        assert "appkit-secrets login" in missing.output
        assert "github:octocat" in result.output


class TestAppkitVaultProvider:
    def test_resolve(self, monkeypatch: pytest.MonkeyPatch) -> None:
        assert resolve_provider("Azure") == "azure"
        assert resolve_provider("APPKIT_VAULT") == "appkit_vault"
        monkeypatch.setenv("SECRET_PROVIDER", "appkit_vault")
        assert resolve_provider(None, platform="linux") == "appkit_vault"
        with pytest.raises(SecretStoreError, match="aws_ssm"):
            resolve_provider("aws_ssm")

    def test_namespace(self, store: MemoryStore) -> None:
        invoke("-p", "appkit_vault", "list")
        invoke("-p", "appkit_vault", "-n", "other", "list")

        assert store.opened == [None, "other"]  # type: ignore[attr-defined]

    @pytest.mark.parametrize(
        ("value", "shown"),
        [
            ("short", "••••••••"),
            ("elevenchars", "••••••••"),
            ("twelve-chars", "••••••••hars"),
        ],
    )
    def test_mask(self, value: str, shown: str) -> None:
        assert mask(value) == shown

    def test_list_is_masked(self, store: MemoryStore) -> None:
        store.values = {
            "api-key": "sk-1234567890abcd",  # betterleaks:allow
            "pw": "hunter2",  # betterleaks:allow
        }

        result = invoke("-p", "appkit_vault", "list")
        names = invoke("-p", "appkit_vault", "list", "--names-only")

        assert result.exit_code == 0, result.output
        assert "••••••••abcd" in result.output
        assert "sk-1234567890" not in result.output
        assert "hunter2" not in result.output
        assert names.output == "api-key\npw\n"

    def test_not_logged_in(self, store: MemoryStore) -> None:
        store.broken = True

        result = invoke("-p", "appkit_vault", "list")

        assert result.exit_code == 1
        assert "appkit-secrets login" in result.output

    def test_check(self, store: MemoryStore, tmp_path: Path) -> None:
        (tmp_path / "config.yaml").write_text("db: secret:mn-db-password\n")
        store.values = {"mn-db-password": "x"}

        result = invoke("-p", "appkit_vault", "check", "--config-dir", str(tmp_path))

        assert result.exit_code == 0, result.output


DOTENV = """\
# database
PROFILES=local
SECRET_PROVIDER=local
mn-db-password='s3cret-password-value'  # betterleaks:allow
MN_OPENAI_API_KEY=sk-abcdefgh12345678
mn-existing=same-value
mn-changed=new-value
mn-empty=
UNRELATED=keep-me
MULTI="line one
line two"
"""

CONFIG = """\
database:
  password: secret:mn-db-password
openai:
  key: secret:mn-openai-api-key
a: secret:mn-existing
b: secret:mn-changed
c: secret:mn-empty
d: secret:mn-not-in-env
"""


class TestImportEnv:
    @pytest.fixture
    def files(self, tmp_path: Path, store: MemoryStore) -> Path:
        (tmp_path / ".env").write_text(DOTENV)
        (tmp_path / ".env").chmod(0o600)
        config = tmp_path / "configuration"
        config.mkdir()
        (config / "config.yaml").write_text(CONFIG)
        store.values = {"mn-existing": "same-value", "mn-changed": "old-value"}
        return tmp_path

    def run(self, files: Path, *args: str) -> Any:
        return invoke(
            "-p",
            "appkit_vault",
            "import-env",
            "--env-file",
            str(files / ".env"),
            "--config-dir",
            str(files / "configuration"),
            *args,
        )

    def test_dry_run(self, files: Path, store: MemoryStore) -> None:
        result = self.run(files, "--dry-run", "--prune")

        assert result.exit_code == 0, result.output
        assert "mn-db-password" in result.output
        assert "mn-openai-api-key" in result.output
        assert "s3cret" not in result.output
        assert "UNRELATED" not in result.output
        assert store.values == {"mn-existing": "same-value", "mn-changed": "old-value"}
        assert (files / ".env").read_text() == DOTENV
        assert not (files / ".env.bak").exists()

    def test_import_skips_existing(self, files: Path, store: MemoryStore) -> None:
        result = self.run(files)

        assert result.exit_code == 0, result.output
        assert store.values["mn-db-password"] == "s3cret-password-value"
        assert store.values["mn-openai-api-key"] == "sk-abcdefgh12345678"
        assert store.values["mn-changed"] == "old-value"
        assert "mn-empty" not in store.values

    def test_overwrite_and_include(self, files: Path, store: MemoryStore) -> None:
        result = self.run(files, "--overwrite", "--include", "UNRELATED")

        assert result.exit_code == 0, result.output
        assert store.values["mn-changed"] == "new-value"
        assert store.values["UNRELATED"] == "keep-me"

    def test_failed_entry_is_not_pruned(self, files: Path, store: MemoryStore) -> None:
        result = self.run(files, "--include", "BAD_NAME", "--include", "gone")
        (files / ".env").write_text(DOTENV + "BAD_NAME=x\n")

        result = self.run(files, "--include", "BAD_NAME", "--prune")

        assert result.exit_code == 1, result.output
        assert "invalid name" in result.output
        assert "BAD_NAME=x" in (files / ".env").read_text()

    def test_prune(self, files: Path, store: MemoryStore) -> None:
        result = self.run(files, "--prune")

        assert result.exit_code == 0, result.output
        remaining = (files / ".env").read_text()
        assert remaining == (
            "# database\n"
            "PROFILES=local\n"
            "mn-changed=new-value\n"
            "mn-empty=\n"
            "UNRELATED=keep-me\n"
            'MULTI="line one\nline two"\n'
        )
        backup = files / ".env.bak"
        assert backup.read_text() == DOTENV
        assert stat.S_IMODE(backup.stat().st_mode) == 0o600
        assert stat.S_IMODE((files / ".env").stat().st_mode) == 0o600

    def test_prune_keeps_earlier_backups(self, files: Path, store: MemoryStore) -> None:
        (files / ".env.bak").write_text("older")

        self.run(files, "--prune")

        assert (files / ".env.bak").read_text() == "older"
        assert len(list(files.glob(".env.bak*"))) == 2

    def test_not_logged_in(self, files: Path, store: MemoryStore) -> None:
        store.broken = True

        result = self.run(files, "--prune")

        assert result.exit_code == 1
        assert "appkit-secrets login" in result.output
        assert (files / ".env").read_text() == DOTENV

    def test_missing_file(self, files: Path) -> None:
        (files / ".env").unlink()

        assert self.run(files).exit_code == 1


SEED_VALUES = """\
# Values for a fresh vault
mn-db-password=dev-password
mn-openai-api-key=@random-key
mn-existing=other-value
"""


class TestSeed:
    @pytest.fixture
    def files(self, tmp_path: Path, store: MemoryStore) -> Path:
        (tmp_path / "vault-seed.env").write_text(SEED_VALUES)
        config = tmp_path / "configuration"
        config.mkdir()
        (config / "config.yaml").write_text(CONFIG)
        store.values = {"mn-existing": "kept"}
        return tmp_path

    def run(self, files: Path, *args: str) -> Any:
        return invoke(
            "-p",
            "appkit_vault",
            "import-env",
            "--env-file",
            str(files / "vault-seed.env"),
            "--config-dir",
            str(files / "configuration"),
            "--placeholders",
            *args,
        )

    def test_seeds_every_referenced_name(self, files: Path, store: MemoryStore) -> None:
        result = self.run(files)

        assert result.exit_code == 0, result.output
        assert store.values["mn-db-password"] == "dev-password"
        assert len(store.values["mn-openai-api-key"]) == 44
        assert store.values["mn-not-in-env"] == "change-me"
        assert store.values["mn-empty"] == "change-me"
        assert store.values["mn-existing"] == "kept"
        assert "imported (generated)" in result.output
        assert "imported (placeholder)" in result.output

    def test_never_replaces_with_placeholders(
        self, files: Path, store: MemoryStore
    ) -> None:
        store.values["mn-not-in-env"] = "real"
        store.values["mn-openai-api-key"] = "real-key"

        result = self.run(files, "--overwrite")

        assert result.exit_code == 0, result.output
        assert store.values["mn-not-in-env"] == "real"
        assert store.values["mn-openai-api-key"] == "real-key"
        assert store.values["mn-existing"] == "other-value"

    def test_dry_run(self, files: Path, store: MemoryStore) -> None:
        result = self.run(files, "--dry-run")

        assert result.exit_code == 0, result.output
        assert "would import (placeholder)" in result.output
        assert store.values == {"mn-existing": "kept"}

    def test_prune_leaves_seed_file_lines_of_placeholders(
        self, files: Path, store: MemoryStore
    ) -> None:
        result = self.run(files, "--prune")

        assert result.exit_code == 0, result.output
        assert "mn-db-password" not in (files / "vault-seed.env").read_text()


def test_seed_tags_on_key_vault_store() -> None:
    from unittest.mock import MagicMock

    from appkit_commons.cli.import_env import Item, _store_value
    from appkit_commons.configuration.secret_backends.azure import AzureKeyVaultStore

    client = MagicMock()
    vault_store = AzureKeyVaultStore(client, None)

    _store_value(vault_store, Item("mn-a", "", "change-me", "placeholder"), seed=True)
    _store_value(vault_store, Item("mn-b", "mn-b", "x"), seed=False)

    client.set_secret.assert_any_call(
        "mn-a", "change-me", tags={"seeded": "placeholder"}
    )
    client.set_secret.assert_any_call("mn-b", "x", tags=None)
