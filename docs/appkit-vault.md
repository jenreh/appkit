# appkit-vault: the local secret store

`appkit-vault` is a secret store for development that speaks the Azure Key Vault
secrets API. It lives in its own repository,
[jenreh/appkit-vault](https://github.com/jenreh/appkit-vault), and runs on your Mac,
not in the devcontainer. Its docs cover the GitHub OAuth app, installing and
starting it, the web interface and the threat model.

This page covers the appkit side: how the application and `appkit-secrets` reach
the vault.

## Provider names

Both names reach the vault through the Azure Key Vault client of `appkit-commons`:

| Setting | URL | Login |
|---|---|---|
| `SECRET_PROVIDER=appkit_vault` | `APPKIT_VAULT_URL`, default `https://localhost:8443` | `appkit-secrets login` |
| `SECRET_PROVIDER=azure` | `AZURE_KEY_VAULT_URL` | `appkit-secrets login` for a local host, `az login` for `*.vault.azure.net` |

Local hosts are `localhost`, `127.0.0.1`, `::1`, `host.container.internal`,
`host.docker.internal` and the names in `VAULT_ALLOWED_HOSTS`. Any other host that
is not an Azure Key Vault is refused, so no vault token leaves the machine.
`APPKIT_VAULT_CA_BUNDLE` (or `AZURE_KEY_VAULT_CA_BUNDLE`) points at the vault's
`ca.pem`. The login cache is keyed by URL, so both names share one login.

## Devcontainer

The devcontainer reaches the vault on the Mac at
`https://host.container.internal:8443`. Apple Container needs a DNS rule for that
name. Run this on the Mac once, and again after every restart of the Mac:

```bash
task vault:host-dns
```

It asks for your password and turns off iCloud Private Relay while the rule
exists. With OrbStack or Docker Desktop set `APPKIT_VAULT_URL` to
`https://host.docker.internal:8443` in the shell that starts the devcontainer.

The container mounts `~/.config/appkit/vault-certs` read only and sets
`SECRET_PROVIDER`, `APPKIT_VAULT_URL` and `APPKIT_VAULT_CA_BUNDLE`. Sign in once:

```bash
appkit-secrets login
```

The login lasts 30 days from its last use and survives rebuilds (it is kept in
the `appkit-dev-state` volume).

## Host development (macOS)

`reflex run` on the host reads from the same vault. Set these in your **shell
profile**, not in `.env`: the host and the devcontainer share `.env`, and `.env`
overrides the environment.

```bash
export SECRET_PROVIDER=appkit_vault
export APPKIT_VAULT_CA_BUNDLE="$HOME/.config/appkit/vault-certs/ca.pem"
```

Then sign in once on the host with `uv run appkit-secrets login`. The host keeps its
own login in `~/.config/appkit/vault/`.

## Fill a fresh vault

```bash
task secrets:seed
```

This creates every `secret:<name>` of `configuration/`. Values come from
`.devcontainer/vault-seed.env` (`@random-key` generates a key); all other names
get `change-me`. The tag `seeded=default|generated|placeholder` shows where a
value came from. Existing secrets are never replaced. Replace the placeholders
with `appkit-secrets update <name>` or in the web interface.

## Move your secrets out of `.env`

```bash
task secrets:import -- --dry-run
```

```bash
task secrets:import -- --prune
```

```bash
appkit-secrets check --all-profiles
```

`import-env` takes the keys that a `secret:` reference in `configuration/` needs,
plus `--include NAME`. Existing secrets are kept unless you pass `--overwrite`.
`--prune` removes the imported lines and `SECRET_PROVIDER` from `.env` and keeps
the old file as `.env.bak`. **Delete `.env.bak` once the app works**, because it
still holds the secrets.
