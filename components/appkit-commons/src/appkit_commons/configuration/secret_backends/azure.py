import logging
import os
import re
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from http import HTTPStatus
from typing import Any

from appkit_commons.configuration.secret_backends.base import (
    SecretNotFoundError,
    SecretStoreError,
)

logger = logging.getLogger(__name__)

_INVALID_VAULT_CHARS = re.compile(r"[/_.]+")


def create_azure_client() -> Any:
    """Key Vault client for AZURE_KEY_VAULT_URL.

    A real Key Vault uses DefaultAzureCredential (az login). A local appkit-vault
    uses the cached `appkit-secrets login`; any other host is refused.
    """
    vault_url = os.environ.get("AZURE_KEY_VAULT_URL")
    if not vault_url:
        raise RuntimeError(
            "Environment variable 'AZURE_KEY_VAULT_URL' must be set to use "
            "SecretProvider.AZURE"
        )
    from appkit_commons.configuration.secret_backends import (  # noqa: PLC0415
        appkit_vault,
    )

    if not appkit_vault.is_azure_vault(vault_url):
        return appkit_vault.create_appkit_vault_client(vault_url)
    try:
        from azure.identity import (  # noqa: PLC0415
            DefaultAzureCredential,
        )
        from azure.keyvault.secrets import SecretClient  # noqa: PLC0415
    except ImportError as exc:
        raise ImportError(
            "Optional Azure dependencies are required to use SecretProvider.AZURE. "
            "Install 'appkit-commons[azure]' "
            "('azure-identity' and 'azure-keyvault-secrets')."
        ) from exc
    return SecretClient(vault_url=vault_url, credential=DefaultAzureCredential())


def azure_secret_name(name: str, namespace: str | None) -> str:
    """`<namespace>-<name>` lowercased; Key Vault allows only letters, digits, -."""
    if not namespace:
        return name.lower()
    prefix = _INVALID_VAULT_CHARS.sub("-", namespace).strip("-")
    return f"{prefix}-{name}".lower() if prefix else name.lower()


class AzureKeyVaultBackend:
    def __init__(self, client: Any, namespace: str | None = None) -> None:
        self._client = client
        self._namespace = namespace

    def get(self, name: str) -> str:
        vault_name = azure_secret_name(name, self._namespace)
        logger.debug("Reading secret %s from Azure Key Vault", name)
        from azure.core.exceptions import ResourceNotFoundError  # noqa: PLC0415

        try:
            secret = self._client.get_secret(vault_name)
        except ResourceNotFoundError as exc:
            raise SecretNotFoundError(
                f"Secret '{name}' not found in Azure Key Vault"
            ) from exc
        if not secret.value:
            raise SecretNotFoundError(f"Secret '{name}' not found in Azure Key Vault")
        return str(secret.value)


@dataclass(frozen=True)
class SecretEntry:
    name: str
    updated: datetime | None
    enabled: bool


@contextmanager
def _store_errors(name: str = "") -> Iterator[None]:
    """Turn Azure SDK exceptions into the errors the CLI reports."""
    from azure.core.exceptions import (  # noqa: PLC0415
        AzureError,
        ClientAuthenticationError,
        ResourceExistsError,
        ResourceNotFoundError,
        ServiceRequestError,
    )

    try:
        yield
    except ClientAuthenticationError as exc:
        raise SecretStoreError(exc.message) from exc
    except ResourceNotFoundError as exc:
        raise SecretNotFoundError(f"Secret '{name}' not found") from exc
    except ResourceExistsError as exc:
        raise SecretStoreError(
            f"Secret '{name}' is deleted but recoverable; purge it first "
            "(`appkit-secrets delete --purge`) or recover it."
        ) from exc
    except ServiceRequestError as exc:
        raise SecretStoreError(f"Cannot reach the Key Vault: {exc.message}") from exc
    except AzureError as exc:
        raise SecretStoreError(exc.message) from exc


class AzureKeyVaultStore:
    """Writable secret store on Azure Key Vault or the Key Vault API of appkit-vault."""

    def __init__(self, client: Any, namespace: str | None = None) -> None:
        self._client = client
        self._namespace = namespace

    def _vault_name(self, name: str) -> str:
        return azure_secret_name(name, self._namespace)

    def get(self, name: str) -> str:
        with _store_errors(name):
            return AzureKeyVaultBackend(self._client, self._namespace).get(name)

    def exists(self, name: str) -> bool:
        from azure.core.exceptions import (  # noqa: PLC0415
            HttpResponseError,
            ResourceNotFoundError,
        )

        with _store_errors(name):
            try:
                self._client.get_secret(self._vault_name(name))
            except ResourceNotFoundError:
                return False
            except HttpResponseError as exc:
                # A disabled secret cannot be read but is there.
                if (
                    exc.status_code != HTTPStatus.FORBIDDEN
                    or "disabled" not in str(exc).lower()
                ):
                    raise
            return True

    def set(self, name: str, value: str, *, tags: dict[str, str] | None = None) -> None:
        with _store_errors(name):
            self._client.set_secret(self._vault_name(name), value, tags=tags)

    def delete(self, name: str, *, purge: bool = False) -> None:
        """Soft delete; `purge` removes it for good."""
        from azure.core.exceptions import ResourceNotFoundError  # noqa: PLC0415

        vault_name = self._vault_name(name)
        with _store_errors(name):
            try:
                self._client.begin_delete_secret(vault_name).wait()
            except ResourceNotFoundError:
                if not purge:
                    raise
            if purge:
                self._client.purge_deleted_secret(vault_name)

    def list_entries(self) -> list[SecretEntry]:
        """The secrets of the namespace, without values."""
        prefix = azure_secret_name("", self._namespace) if self._namespace else ""
        with _store_errors():
            entries = [
                SecretEntry(
                    item.name[len(prefix) :], item.updated_on, item.enabled is not False
                )
                for item in self._client.list_properties_of_secrets()
                if item.name.lower().startswith(prefix)
            ]
        return sorted(entries, key=lambda entry: entry.name)

    def list_names(self) -> list[str]:
        return [entry.name for entry in self.list_entries()]


def create_azure_store(namespace: str | None) -> AzureKeyVaultStore:
    return AzureKeyVaultStore(create_azure_client(), namespace)
