"""`appkit-secrets import-env`: move secrets from a dotenv file into the store.

With `--placeholders` it also seeds a fresh vault: every `secret:` name that the
file does not hold gets `change-me`, and `@random-key` values become new keys.
"""

import base64
import io
import os
import secrets
import tempfile
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated

import typer
from dotenv import dotenv_values
from dotenv.parser import parse_stream

from appkit_commons.cli.secret_check import required_secret_names
from appkit_commons.configuration.secret_backends import SecretStore, SecretStoreError
from appkit_commons.configuration.secret_backends.azure import AzureKeyVaultStore
from appkit_commons.configuration.secret_backends.env import env_candidates
from appkit_commons.configuration.secret_backends.settings import SECRET_PROVIDER_ENV

PLACEHOLDER = "change-me"
RANDOM_KEY = "@random-key"


@dataclass(frozen=True)
class Item:
    name: str
    key: str
    value: str
    # Where a seeded value came from: default, generated or placeholder.
    origin: str = "default"


def _resolve(value: str) -> tuple[str, str]:
    if value == RANDOM_KEY:
        return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode(), "generated"
    return value, "default"


def select(
    env_file: Path,
    config_dir: Path,
    include: list[str],
    *,
    placeholders: bool = False,
) -> tuple[list[Item], list[str]]:
    """The entries to import, and `--include` names that are missing.

    With `placeholders` every referenced name missing from the file is an item
    with the value `change-me` and no file line.
    """
    values = dotenv_values(env_file)
    wanted = required_secret_names(config_dir, [], all_profiles=True)
    items: dict[str, Item] = {}
    missing: list[str] = []
    for name in sorted(wanted | set(include)):
        key = next((k for k in env_candidates(name) if values.get(k) is not None), None)
        if key is not None:
            value, origin = _resolve(values[key] or "")
            items[name] = Item(name, key, value, origin)
        elif placeholders and name in wanted:
            items[name] = Item(name, "", PLACEHOLDER, "placeholder")
        elif name in include:
            missing.append(name)
    return list(items.values()), missing


def _store_value(store: SecretStore, item: Item, *, seed: bool) -> None:
    if seed and isinstance(store, AzureKeyVaultStore):
        store.set(item.name, item.value, tags={"seeded": item.origin})
    else:
        store.set(item.name, item.value)


def _import(
    store: SecretStore,
    item: Item,
    *,
    overwrite: bool,
    dry_run: bool,
    seed: bool = False,
) -> tuple[str, bool]:
    """What happened to one entry, and whether the file line may be removed."""
    if not item.value:
        return "skipped (empty)", False
    if store.exists(item.name):
        # A placeholder or a generated key never replaces a stored value.
        if item.origin != "default":
            return "skipped (exists)", False
        if store.get(item.name) == item.value:
            return "unchanged", True
        if not overwrite:
            return "skipped (exists; use --overwrite)", False
    if dry_run:
        return f"would import ({item.origin})" if seed else "would import", False
    _store_value(store, item, seed=seed)
    return (f"imported ({item.origin})" if seed else "imported"), bool(item.key)


def _write_private(path: Path, content: str, mode: int) -> None:
    descriptor, temp_name = tempfile.mkstemp(dir=path.parent, prefix=".env-")
    temp = Path(temp_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(content)
        temp.chmod(mode)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def prune(env_file: Path, keys: set[str]) -> Path:
    """Remove the lines of `keys`; the old file is kept as `<name>.bak`."""
    content = env_file.read_text(encoding="utf-8")
    backup = env_file.with_name(f"{env_file.name}.bak")
    if backup.exists():
        stamp = datetime.now(UTC).strftime("%Y%m%d%H%M%S%f")
        backup = env_file.with_name(f"{env_file.name}.bak.{stamp}")
    _write_private(backup, content, 0o600)
    kept = "".join(
        binding.original.string
        for binding in parse_stream(io.StringIO(content))
        if binding.key not in keys
    )
    _write_private(env_file, kept, env_file.stat().st_mode & 0o777)
    return backup


def register(
    app: typer.Typer,
    cli_errors: Callable[[], AbstractContextManager[None]],
    open_store: Callable[[typer.Context], SecretStore],
) -> None:
    """Add `import-env` to the CLI."""

    @app.command("import-env")
    def import_env(
        ctx: typer.Context,
        env_file: Annotated[Path, typer.Option(help="The dotenv file to read.")] = Path(
            ".env"
        ),
        include: Annotated[
            list[str] | None,
            typer.Option(help="Also import this name (repeatable)."),
        ] = None,
        overwrite: Annotated[
            bool, typer.Option("--overwrite", help="Replace existing secrets.")
        ] = False,
        dry_run: Annotated[
            bool, typer.Option("--dry-run", help="Only show what would happen.")
        ] = False,
        prune_file: Annotated[
            bool,
            typer.Option("--prune", help="Remove imported lines (keeps .env.bak)."),
        ] = False,
        config_dir: Annotated[
            Path | None,
            typer.Option(help="Configuration directory (default: ./configuration)."),
        ] = None,
        placeholders: Annotated[
            bool,
            typer.Option(
                "--placeholders",
                help="Seed a vault: missing names get 'change-me', "
                "'@random-key' values a new key, all tagged 'seeded'.",
            ),
        ] = False,
    ) -> None:
        """Import the secrets the configuration references from a dotenv file."""
        from appkit_commons.cli.secrets_app import mask  # noqa: PLC0415

        with cli_errors():
            if not env_file.is_file():
                raise SecretStoreError(f"{env_file} does not exist.")
            items, missing = select(
                env_file,
                config_dir or Path.cwd() / "configuration",
                include or [],
                placeholders=placeholders,
            )
            for name in missing:
                typer.echo(f"Not in {env_file}: {name}", err=True)
            store = open_store(ctx)
            # Fails here, before anything changes, when not logged in.
            store.list_names()
            removable: set[str] = set()
            failed = 0
            for item in items:
                try:
                    status, done = _import(
                        store,
                        item,
                        overwrite=overwrite,
                        dry_run=dry_run,
                        seed=placeholders,
                    )
                except SecretStoreError as exc:
                    status, done = f"failed: {exc}", False
                    failed += 1
                if done:
                    removable.add(item.key)
                typer.echo(f"{item.name}  {mask(item.value)}  {status}")
            typer.echo(f"{len(items)} secrets found in {env_file}")
            if prune_file and not dry_run and removable:
                _prune_and_report(env_file, removable, ctx)
            if failed:
                raise typer.Exit(1)


def _prune_and_report(env_file: Path, keys: set[str], ctx: typer.Context) -> None:
    values = dotenv_values(env_file)
    # Left in place it would override the vault provider of the devcontainer.
    provider = (ctx.find_root().params.get("provider") or "").lower()
    drops_provider = provider == "appkit_vault"
    if drops_provider and SECRET_PROVIDER_ENV in values:
        keys = keys | {SECRET_PROVIDER_ENV}
    backup = prune(env_file, keys)
    typer.echo(f"Removed {len(keys)} lines from {env_file}; old file: {backup}")
    typer.echo(f"Delete {backup} once everything works; it holds the secrets.")
    if SECRET_PROVIDER_ENV in keys:
        typer.echo(
            "SECRET_PROVIDER was removed. Outside the devcontainer set "
            "SECRET_PROVIDER=appkit_vault in your shell."
        )
