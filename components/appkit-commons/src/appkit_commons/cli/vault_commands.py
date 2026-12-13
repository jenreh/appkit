"""`appkit-secrets login | logout | whoami` for the local appkit-vault."""

import time
import webbrowser
from collections.abc import Callable
from contextlib import AbstractContextManager
from http import HTTPStatus
from typing import Annotated, Any

import httpx
import typer

from appkit_commons.configuration.secret_backends.appkit_vault import (
    AppkitVaultCredential,
    TokenCache,
    is_azure_vault,
    login_hint,
    provider_vault_url,
    require_local_vault,
    token_entry,
    vault_client,
)
from appkit_commons.configuration.secret_backends.base import SecretStoreError
from appkit_commons.configuration.secret_backends.settings import provider_name

DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"

ErrorHandler = Callable[[], AbstractContextManager[None]]
VaultUrl = Annotated[
    str | None,
    typer.Option(
        "--vault-url",
        help="Local vault (default: AZURE_KEY_VAULT_URL for --provider azure, "
        "else APPKIT_VAULT_URL).",
    ),
]


def _vault_url(ctx: typer.Context, explicit: str | None) -> str:
    """--vault-url, else the URL of the selected provider."""
    if explicit is not None:
        url = explicit
    else:
        provider = ctx.find_root().params.get("provider") or provider_name()
        url = provider_vault_url((provider or "").strip().lower())
    if not url:
        raise SecretStoreError("Set APPKIT_VAULT_URL or pass --vault-url.")
    if is_azure_vault(url):
        raise SecretStoreError(
            f"{url} is an Azure Key Vault; sign in to it with `az login`."
        )
    require_local_vault(url)
    return url


def _json(response: httpx.Response) -> dict[str, Any]:
    try:
        data = response.json()
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise SecretStoreError(f"The vault answered {response.status_code}.")
    return data


def _ok(response: httpx.Response) -> dict[str, Any]:
    data = _json(response)
    if response.status_code != HTTPStatus.OK:
        raise SecretStoreError(
            data.get("error_description") or f"Status {response.status_code}."
        )
    return data


def _open_browser(url: str) -> None:
    try:
        webbrowser.open(url)
    except webbrowser.Error:
        typer.echo("Open the address above in your browser.")


def _poll(http: httpx.Client, flow: dict[str, Any]) -> dict[str, Any]:
    interval = int(flow["interval"])
    deadline = time.monotonic() + int(flow["expires_in"])
    while time.monotonic() < deadline:
        time.sleep(interval)
        response = http.post(
            "/auth/token",
            data={"grant_type": DEVICE_GRANT, "device_code": flow["device_code"]},
        )
        data = _json(response)
        if response.status_code == HTTPStatus.OK:
            return data
        match data.get("error"):
            case "authorization_pending":
                continue
            case "slow_down":
                interval += 5
            case error:
                raise SecretStoreError(data.get("error_description") or str(error))
    raise SecretStoreError("The login timed out.")


def _login(url: str) -> str:
    with vault_client(url) as http:
        flow = _ok(http.post("/auth/device"))
        address = flow["verification_uri"]
        typer.echo(f"Sign in with GitHub: {address}")
        typer.echo(f"Enter the code {flow['user_code']}")
        typer.echo("Enter it only if you started this login yourself.")
        _open_browser(address)
        tokens = _poll(http, flow)
    cache = TokenCache()
    with cache.lock():
        cache.save(url, token_entry(tokens, time.time()))
    return tokens.get("principal", "")


def register(app: typer.Typer, cli_errors: ErrorHandler) -> None:
    """Add `login`, `logout` and `whoami` to the CLI."""

    @app.command()
    def login(ctx: typer.Context, vault_url: VaultUrl = None) -> None:
        """Sign in to the local vault with GitHub (device code)."""
        with cli_errors():
            url = _vault_url(ctx, vault_url)
            try:
                principal = _login(url)
            except httpx.HTTPError as exc:
                raise SecretStoreError(f"Cannot reach the vault at {url}.") from exc
            typer.echo(f"Logged in as {principal}")

    @app.command()
    def logout(ctx: typer.Context, vault_url: VaultUrl = None) -> None:
        """Revoke the login and forget its tokens."""
        with cli_errors():
            url = _vault_url(ctx, vault_url)
            cache = TokenCache()
            with cache.lock():
                entry = cache.load(url)
                if entry is None:
                    typer.echo("Not logged in.")
                    return
                cache.delete(url)
            try:
                with vault_client(url) as http:
                    token = {"token": entry["refresh_token"]}
                    _ok(http.post("/auth/revoke", data=token))
            except httpx.HTTPError as exc:
                raise SecretStoreError(
                    f"Removed the local login, but cannot reach {url} to revoke it."
                ) from exc
            typer.echo("Logged out")

    @app.command()
    def whoami(ctx: typer.Context, vault_url: VaultUrl = None) -> None:
        """Show who is logged in to the local vault."""
        with cli_errors():
            url = _vault_url(ctx, vault_url)
            if TokenCache().load(url) is None:
                raise SecretStoreError(login_hint(url))
            try:
                token = _current_token(url)
                with vault_client(url) as http:
                    response = http.get(
                        "/auth/whoami", headers={"Authorization": f"Bearer {token}"}
                    )
            except httpx.HTTPError as exc:
                raise SecretStoreError(f"Cannot reach the vault at {url}.") from exc
            if response.status_code == HTTPStatus.UNAUTHORIZED:
                raise SecretStoreError(login_hint(url))
            typer.echo(_ok(response)["principal"])


def _current_token(url: str) -> str:
    """The cached access token, renewed when needed."""
    from azure.core.exceptions import ClientAuthenticationError  # noqa: PLC0415

    try:
        return AppkitVaultCredential(url).get_token().token
    except ClientAuthenticationError as exc:
        raise SecretStoreError(exc.message) from exc
