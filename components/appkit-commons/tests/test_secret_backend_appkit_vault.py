"""The client side of the local vault: host check, login cache, credential, store."""

import stat
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock
from urllib.parse import parse_qs

import httpx
import pytest
from azure.core.exceptions import (
    ClientAuthenticationError,
    HttpResponseError,
    ResourceExistsError,
    ResourceNotFoundError,
    ServiceRequestError,
)

from appkit_commons.configuration.secret_backends import appkit_vault, azure
from appkit_commons.configuration.secret_backends.appkit_vault import (
    AppkitVaultCredential,
    TokenCache,
    is_azure_vault,
    require_local_vault,
)
from appkit_commons.configuration.secret_backends.base import (
    SecretNotFoundError,
    SecretStoreError,
)

URL = "https://localhost:8443"
NOW = 1_800_000_000.0


@pytest.fixture(autouse=True)
def config_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    directory = tmp_path / "vault-config"
    monkeypatch.setenv("APPKIT_VAULT_CONFIG_DIR", str(directory))
    monkeypatch.delenv("VAULT_ALLOWED_HOSTS", raising=False)
    monkeypatch.delenv("APPKIT_VAULT_CA_BUNDLE", raising=False)
    monkeypatch.delenv("APPKIT_VAULT_URL", raising=False)
    return directory


def entry(expires_on: float, refresh: str = "refresh-1") -> dict[str, Any]:
    return {
        "access_token": "access-1",
        "refresh_token": refresh,
        "expires_on": int(expires_on),
        "principal": "github:octocat",
    }


class Server:
    def __init__(self, status: int = 200, fail: bool = False) -> None:
        self.status = status
        self.fail = fail
        self.requests: list[dict[str, str]] = []

    def client(self, url: str) -> httpx.Client:
        def handle(request: httpx.Request) -> httpx.Response:
            if self.fail:
                raise httpx.ConnectError("refused")
            form = parse_qs(request.content.decode())
            self.requests.append({k: v[0] for k, v in form.items()})
            if self.status != 200:
                return httpx.Response(self.status, json={"error": "invalid_grant"})
            return httpx.Response(
                200,
                json={
                    "access_token": "access-2",
                    "refresh_token": "refresh-2",
                    "expires_in": 3600,
                    "principal": "github:octocat",
                },
            )

        return httpx.Client(base_url=url, transport=httpx.MockTransport(handle))


def credential(server: Server) -> AppkitVaultCredential:
    return AppkitVaultCredential(URL, http=server.client(URL), clock=lambda: NOW)


class TestHosts:
    @pytest.mark.parametrize(
        "url",
        [
            "https://my.vault.azure.net/",
            "https://my.vault.azure.cn",
            "https://my.vault.usgovcloudapi.net",
            "https://my.vault.microsoftazure.de",
        ],
    )
    def test_azure_clouds(self, url: str) -> None:
        assert is_azure_vault(url)

    @pytest.mark.parametrize(
        "url",
        [
            "https://localhost:8443",
            "https://127.0.0.1:8443",
            "https://[::1]:8443",
            "https://host.container.internal:8443",
            "https://host.docker.internal:8443",
        ],
    )
    def test_local(self, url: str) -> None:
        assert not is_azure_vault(url)
        require_local_vault(url)

    def test_extra_host(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("VAULT_ALLOWED_HOSTS", "my-vault")

        require_local_vault("https://my-vault:8443")

    @pytest.mark.parametrize(
        "url",
        [
            "https://evil.example",
            "https://vault.azure.net.evil.example",
            "https://localhost.evil.example",
            "https://192.168.1.10:8443",
            "http://localhost:8443",
            "https://localhost@evil.example",
            "https://evil.example\\@localhost",
            "not a url",
        ],
    )
    def test_remote_is_refused(self, url: str) -> None:
        with pytest.raises(SecretStoreError, match="refusing"):
            require_local_vault(url)


class TestTokenCache:
    def test_round_trip_with_private_file(self, config_dir: Path) -> None:
        cache = TokenCache()
        cache.save("https://Localhost:8443/", entry(NOW))

        path = config_dir / "credentials.json"

        assert cache.load(URL) == entry(NOW)
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert stat.S_IMODE(config_dir.stat().st_mode) == 0o700

    def test_delete(self) -> None:
        cache = TokenCache()
        cache.save(URL, entry(NOW))

        cache.delete(URL)

        assert cache.load(URL) is None

    def test_corrupt_file_means_logged_out(self, config_dir: Path) -> None:
        config_dir.mkdir()
        (config_dir / "credentials.json").write_text("{broken")

        assert TokenCache().load(URL) is None

    def test_default_location(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.delenv("APPKIT_VAULT_CONFIG_DIR")

        assert (
            TokenCache().path == Path.home() / ".config/appkit/vault/credentials.json"
        )


class TestCredential:
    def test_uses_cached_token(self) -> None:
        TokenCache().save(URL, entry(NOW + 3000))
        server = Server()

        token = credential(server).get_token(
            "https://vault.azure.net/.default", tenant_id="x", enable_cae=True
        )

        assert token.token == "access-1"
        assert token.expires_on == NOW + 3000
        assert server.requests == []

    def test_refreshes_near_expiry_and_persists_rotation(self) -> None:
        TokenCache().save(URL, entry(NOW + 200))
        server = Server()

        token = credential(server).get_token("scope")

        assert token.token == "access-2"
        assert server.requests == [
            {"grant_type": "refresh_token", "refresh_token": "refresh-1"}
        ]
        saved = TokenCache().load(URL)
        assert saved["refresh_token"] == "refresh-2"
        assert saved["expires_on"] == NOW + 3600

    @pytest.mark.parametrize("cached", [None, entry(NOW - 1)])
    def test_missing_or_rejected_login(self, cached: dict[str, Any] | None) -> None:
        if cached:
            TokenCache().save(URL, cached)

        with pytest.raises(ClientAuthenticationError, match="appkit-secrets login"):
            credential(Server(status=400)).get_token("scope")

    def test_unreachable_vault(self) -> None:
        TokenCache().save(URL, entry(NOW))

        with pytest.raises(ClientAuthenticationError, match="Cannot reach"):
            credential(Server(fail=True)).get_token("scope")

    def test_tokens_are_not_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        caplog.set_level("DEBUG")
        TokenCache().save(URL, entry(NOW))

        credential(Server()).get_token("scope")

        for secret in ("access-1", "access-2", "refresh-1", "refresh-2"):
            assert secret not in caplog.text

    def test_remote_url_is_refused(self) -> None:
        with pytest.raises(SecretStoreError):
            AppkitVaultCredential("https://evil.example")

    def test_http_client_ignores_proxies(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("HTTPS_PROXY", "http://proxy:3128")

        client = appkit_vault.vault_client(URL)

        assert client.trust_env is False


class TestCreateClient:
    @pytest.fixture
    def secret_client(self, monkeypatch: pytest.MonkeyPatch) -> MagicMock:
        mock = MagicMock()
        monkeypatch.setattr("azure.keyvault.secrets.SecretClient", mock)
        monkeypatch.setattr("azure.identity.DefaultAzureCredential", MagicMock())
        return mock

    def test_azure_uses_az_login(
        self, secret_client: MagicMock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("AZURE_KEY_VAULT_URL", "https://my.vault.azure.net/")

        azure.create_azure_client()

        kwargs = secret_client.call_args.kwargs
        assert set(kwargs) == {"vault_url", "credential"}
        assert not isinstance(kwargs["credential"], AppkitVaultCredential)

    def test_local_vault(
        self, secret_client: MagicMock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("APPKIT_VAULT_URL", "https://host.container.internal:8443")
        monkeypatch.setenv("APPKIT_VAULT_CA_BUNDLE", "/vault-certs/ca.pem")

        appkit_vault.create_appkit_vault_client()

        kwargs = secret_client.call_args.kwargs
        assert kwargs["vault_url"] == "https://host.container.internal:8443"
        assert isinstance(kwargs["credential"], AppkitVaultCredential)
        assert kwargs["verify_challenge_resource"] is False
        assert kwargs["connection_verify"] == "/vault-certs/ca.pem"

    def test_local_vault_default_url(self, secret_client: MagicMock) -> None:
        store = appkit_vault.create_appkit_vault_store("app")

        assert secret_client.call_args.kwargs["vault_url"] == URL
        assert "connection_verify" not in secret_client.call_args.kwargs
        assert isinstance(store, azure.AzureKeyVaultStore)

    @pytest.mark.parametrize(
        "url", ["https://localhost:8443", "https://host.container.internal:8443"]
    )
    def test_azure_provider_with_local_vault(
        self, secret_client: MagicMock, monkeypatch: pytest.MonkeyPatch, url: str
    ) -> None:
        monkeypatch.setenv("AZURE_KEY_VAULT_URL", url)
        monkeypatch.setenv("AZURE_KEY_VAULT_CA_BUNDLE", "/certs/ca.pem")

        azure.create_azure_client()

        kwargs = secret_client.call_args.kwargs
        assert kwargs["vault_url"] == url
        assert isinstance(kwargs["credential"], AppkitVaultCredential)
        assert kwargs["verify_challenge_resource"] is False
        assert kwargs["connection_verify"] == "/certs/ca.pem"

    def test_azure_provider_refuses_other_hosts(
        self, secret_client: MagicMock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("AZURE_KEY_VAULT_URL", "https://evil.example")

        with pytest.raises(SecretStoreError, match="refusing"):
            azure.create_azure_client()

        secret_client.assert_not_called()

    def test_azure_provider_needs_a_url(
        self, secret_client: MagicMock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.delenv("AZURE_KEY_VAULT_URL", raising=False)

        with pytest.raises(RuntimeError, match="AZURE_KEY_VAULT_URL"):
            azure.create_azure_client()

    def test_provider_vault_url(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("AZURE_KEY_VAULT_URL", "https://x.vault.azure.net")

        assert appkit_vault.provider_vault_url("azure") == "https://x.vault.azure.net"
        assert appkit_vault.provider_vault_url("appkit_vault") == URL

    def test_remote_host_is_refused(
        self, secret_client: MagicMock, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("APPKIT_VAULT_URL", "https://evil.example")

        with pytest.raises(SecretStoreError, match="refusing"):
            appkit_vault.create_appkit_vault_client()

        secret_client.assert_not_called()


def properties(name: str, enabled: bool = True) -> MagicMock:
    item = MagicMock(enabled=enabled, updated_on=datetime(2030, 1, 2, tzinfo=UTC))
    item.name = name
    return item


def http_error(kind: type, status: int, message: str) -> Exception:
    error = kind(message=message)
    error.status_code = status
    return error


class TestStore:
    @pytest.fixture
    def client(self) -> MagicMock:
        return MagicMock()

    def test_names_are_prefixed_and_filtered(self, client: MagicMock) -> None:
        client.list_properties_of_secrets.return_value = [
            properties("my-app-db"),
            properties("other-db"),
            properties("My-App-api", enabled=False),
        ]
        store = azure.AzureKeyVaultStore(client, "My/App")

        entries = store.list_entries()

        assert store.list_names() == ["api", "db"]
        assert [e.name for e in entries] == ["api", "db"]
        assert entries[0].enabled is False

    def test_without_namespace(self, client: MagicMock) -> None:
        client.list_properties_of_secrets.return_value = [properties("db")]

        assert azure.AzureKeyVaultStore(client).list_names() == ["db"]

    def test_set_get_delete_purge(self, client: MagicMock) -> None:
        client.get_secret.return_value = MagicMock(value="v")
        store = azure.AzureKeyVaultStore(client, "app")

        store.set("db", "v")
        value = store.get("db")
        store.delete("db")
        store.delete("db", purge=True)

        client.set_secret.assert_called_once_with("app-db", "v", tags=None)
        client.get_secret.assert_called_once_with("app-db")
        assert value == "v"
        assert client.begin_delete_secret.call_count == 2
        client.purge_deleted_secret.assert_called_once_with("app-db")

    def test_purge_of_an_already_deleted_secret(self, client: MagicMock) -> None:
        client.begin_delete_secret.side_effect = ResourceNotFoundError("gone")

        azure.AzureKeyVaultStore(client).delete("db", purge=True)

        client.purge_deleted_secret.assert_called_once_with("db")

    def test_exists(self, client: MagicMock) -> None:
        store = azure.AzureKeyVaultStore(client)

        assert store.exists("a")
        client.get_secret.side_effect = ResourceNotFoundError("no")
        assert not store.exists("a")
        client.get_secret.side_effect = http_error(
            HttpResponseError, 403, "Operation get is not allowed on a disabled secret."
        )
        assert store.exists("a")
        client.get_secret.side_effect = http_error(
            HttpResponseError, 403, "Caller is not authorized"
        )
        with pytest.raises(SecretStoreError):
            store.exists("a")

    @pytest.mark.parametrize(
        ("raised", "expected", "message"),
        [
            (ClientAuthenticationError("run login"), SecretStoreError, "run login"),
            (ResourceNotFoundError("x"), SecretNotFoundError, "not found"),
            (ResourceExistsError("x"), SecretStoreError, "--purge"),
            (ServiceRequestError("x"), SecretStoreError, "Cannot reach"),
            (HttpResponseError("bad name"), SecretStoreError, "bad name"),
        ],
    )
    def test_errors(
        self,
        client: MagicMock,
        raised: Exception,
        expected: type[Exception],
        message: str,
    ) -> None:
        client.set_secret.side_effect = raised

        with pytest.raises(expected, match=message):
            azure.AzureKeyVaultStore(client).set("a", "b")
