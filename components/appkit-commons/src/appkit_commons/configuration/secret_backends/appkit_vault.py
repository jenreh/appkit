"""Login to the local `appkit-vault`: host check, token cache and credential.

`appkit-secrets login` stores the tokens of a vault in `credentials.json` below
`config_dir()`; the CLI and the running app both use them.
"""

import json
import logging
import os
import ssl
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from http import HTTPStatus
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from appkit_commons.configuration.secret_backends.base import SecretStoreError

logger = logging.getLogger(__name__)

CONFIG_DIR_ENV = "APPKIT_VAULT_CONFIG_DIR"
VAULT_URL_ENV = "APPKIT_VAULT_URL"
AZURE_URL_ENV = "AZURE_KEY_VAULT_URL"
CA_BUNDLE_ENV = "APPKIT_VAULT_CA_BUNDLE"
AZURE_CA_BUNDLE_ENV = "AZURE_KEY_VAULT_CA_BUNDLE"
DEFAULT_VAULT_URL = "https://localhost:8443"
APPKIT_HOME = Path.home() / ".config" / "appkit"
"""Root of every appkit setting and data folder on this machine."""
DEFAULT_CONFIG_DIR = APPKIT_HOME / "vault"
ALLOWED_HOSTS_ENV = "VAULT_ALLOWED_HOSTS"
AZURE_SUFFIXES = (
    ".vault.azure.net",
    ".vault.azure.cn",
    ".vault.usgovcloudapi.net",
    ".vault.microsoftazure.de",
)
# The container names reach a vault on the host (Apple Container, Docker Desktop).
LOCAL_HOSTS = frozenset(
    {
        "localhost",
        "127.0.0.1",
        "::1",
        "host.container.internal",
        "host.docker.internal",
    }
)
# A token is renewed when it is valid for less than this.
REFRESH_MARGIN = 300


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def is_azure_vault(url: str) -> bool:
    """A Key Vault of one of the Azure clouds."""
    return "\\" not in url and _host(url).endswith(AZURE_SUFFIXES)


def require_local_vault(url: str) -> None:
    """Vault tokens are only ever sent to this machine."""
    extra = os.environ.get(ALLOWED_HOSTS_ENV, "")
    allowed = LOCAL_HOSTS | {h.strip().lower() for h in extra.split(",") if h.strip()}
    parts = urlsplit(url)
    if (
        parts.scheme != "https"
        or "\\" in url
        or "@" in parts.netloc
        or _host(url) not in allowed
    ):
        raise SecretStoreError(
            f"'{url}' is neither an Azure Key Vault nor a local appkit-vault; "
            "refusing to send credentials there."
        )


def vault_url() -> str:
    """APPKIT_VAULT_URL, or the vault published on this machine."""
    return os.environ.get(VAULT_URL_ENV, "").strip() or DEFAULT_VAULT_URL


def provider_vault_url(provider: str | None) -> str:
    """The vault a provider name points at: AZURE_KEY_VAULT_URL for `azure`."""
    if provider == "azure":
        url = os.environ.get(AZURE_URL_ENV, "").strip()
        if not url:
            raise SecretStoreError(f"Set {AZURE_URL_ENV} or pass --vault-url.")
        return url
    return vault_url()


def ca_bundle() -> str | None:
    """CA certificate of the local vault, under either variable name."""
    return os.environ.get(CA_BUNDLE_ENV) or os.environ.get(AZURE_CA_BUNDLE_ENV)


def cache_key(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}".lower()


def login_hint(url: str) -> str:
    return f"Not logged in to the vault at {url}, run `appkit-secrets login`."


def vault_client(url: str, ca_file: str | None = None) -> httpx.Client:
    """HTTP client for the `/auth` endpoints; environment proxies are ignored."""
    cafile = ca_file or ca_bundle()
    verify: ssl.SSLContext | bool = (
        ssl.create_default_context(cafile=cafile) if cafile else True
    )
    return httpx.Client(base_url=url, verify=verify, trust_env=False, timeout=30)


def token_entry(data: dict[str, Any], now: float) -> dict[str, Any]:
    """What the cache keeps of a token response."""
    return {
        "access_token": data["access_token"],
        "refresh_token": data["refresh_token"],
        "expires_on": int(now) + int(data["expires_in"]),
        "principal": data.get("principal", ""),
    }


def config_dir() -> Path:
    """Folder of the token cache: `APPKIT_VAULT_CONFIG_DIR` or the appkit default."""
    configured = os.environ.get(CONFIG_DIR_ENV)
    return Path(configured) if configured else DEFAULT_CONFIG_DIR


class TokenCache:
    """Tokens by vault URL in a file only the owner can read."""

    def __init__(self, directory: Path | None = None) -> None:
        self.directory = directory or config_dir()
        self.path = self.directory / "credentials.json"

    def load(self, url: str) -> dict[str, Any] | None:
        return self._read().get(cache_key(url))

    def save(self, url: str, entry: dict[str, Any]) -> None:
        self._write({**self._read(), cache_key(url): entry})

    def delete(self, url: str) -> None:
        entries = self._read()
        if entries.pop(cache_key(url), None) is not None:
            self._write(entries)

    @contextmanager
    def lock(self) -> Iterator[None]:
        """Keeps two processes from using one refresh token twice."""
        self._ensure_directory()
        try:
            import fcntl  # noqa: PLC0415
        except ImportError:
            yield
            return
        with (self.directory / ".lock").open("a") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)

    def _ensure_directory(self) -> None:
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)

    def _read(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text())
        except FileNotFoundError:
            return {}
        except (OSError, ValueError):
            logger.warning("Cannot read the vault login cache %s", self.path)
            return {}
        return data if isinstance(data, dict) else {}

    def _write(self, entries: dict[str, Any]) -> None:
        self._ensure_directory()
        # mkstemp creates the file with mode 0600.
        descriptor, temp_name = tempfile.mkstemp(dir=self.directory, prefix=".tmp-")
        temp = Path(temp_name)
        try:
            with os.fdopen(descriptor, "w") as handle:
                json.dump(entries, handle)
                handle.flush()
                os.fsync(handle.fileno())
            temp.replace(self.path)
        finally:
            temp.unlink(missing_ok=True)


class AppkitVaultCredential:
    """azure-core `TokenCredential` backed by the cached `appkit-secrets login`."""

    def __init__(
        self,
        vault_url: str,
        *,
        cache: TokenCache | None = None,
        http: httpx.Client | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        require_local_vault(vault_url)
        self._url = vault_url
        self._cache = cache or TokenCache()
        self._http = http
        self._clock = clock

    def get_token(self, *_scopes: str, **_kwargs: Any) -> Any:
        from azure.core.credentials import AccessToken  # noqa: PLC0415

        entry = self._current()
        return AccessToken(entry["access_token"], entry["expires_on"])

    def _current(self) -> dict[str, Any]:
        entry = self._cache.load(self._url)
        if entry and self._is_fresh(entry):
            return entry
        with self._cache.lock():
            # Another process may have renewed it while we waited.
            entry = self._cache.load(self._url)
            if entry and self._is_fresh(entry):
                return entry
            if not entry:
                raise self._error(login_hint(self._url))
            return self._refresh(entry)

    def _is_fresh(self, entry: dict[str, Any]) -> bool:
        return entry["expires_on"] - self._clock() >= REFRESH_MARGIN

    def _refresh(self, entry: dict[str, Any]) -> dict[str, Any]:
        http = self._http or vault_client(self._url)
        try:
            response = http.post(
                "/auth/token",
                data={
                    "grant_type": "refresh_token",
                    "refresh_token": entry["refresh_token"],
                },
            )
        except httpx.HTTPError as exc:
            raise self._error(f"Cannot reach the vault at {self._url}.") from exc
        if response.status_code != HTTPStatus.OK:
            raise self._error(login_hint(self._url))
        renewed = token_entry(response.json(), self._clock())
        self._cache.save(self._url, renewed)
        logger.debug("Renewed the vault access token")
        return renewed

    @staticmethod
    def _error(message: str) -> Exception:
        from azure.core.exceptions import ClientAuthenticationError  # noqa: PLC0415

        return ClientAuthenticationError(message=message)


def create_appkit_vault_client(url: str | None = None) -> Any:
    """Key Vault SDK client for the local vault, signed in by `appkit-secrets login`.

    `url` defaults to APPKIT_VAULT_URL; `SECRET_PROVIDER=azure` passes its own.
    """
    try:
        from azure.keyvault.secrets import SecretClient  # noqa: PLC0415
    except ImportError as exc:
        raise ImportError(
            "Optional Azure dependencies are required to use SecretProvider."
            "APPKIT_VAULT. Install 'appkit-commons[azure]' "
            "('azure-identity' and 'azure-keyvault-secrets')."
        ) from exc

    url = url or vault_url()
    require_local_vault(url)
    options: dict[str, Any] = {
        # The local vault names the Azure resource, not its own host.
        "verify_challenge_resource": False,
        # No proxy from the environment between the app and its vault.
        "use_env_settings": False,
    }
    if cafile := ca_bundle():
        options["connection_verify"] = cafile
    return SecretClient(vault_url=url, credential=AppkitVaultCredential(url), **options)


def create_appkit_vault_store(namespace: str | None) -> Any:
    """Writable store on the local vault; same naming as Azure Key Vault."""
    from appkit_commons.configuration.secret_backends.azure import (  # noqa: PLC0415
        AzureKeyVaultStore,
    )

    return AzureKeyVaultStore(create_appkit_vault_client(), namespace)
