#!/bin/bash
set -eu

: "${WORKSPACE:?WORKSPACE environment variable must be set}"
sudo chown -R vscode:vscode "$HOME/.persist"

cd "$WORKSPACE"
# Configure git to allow the workspace as a safe directory
git config --global --add safe.directory "$WORKSPACE"
# A ~/.gitconfig copied in from the host can point the GitHub credential helper at a
# host-only gh path; drop it so VS Code's forwarded credential helper is used
for host in https://github.com https://gist.github.com; do
	git config --global --remove-section "credential.$host" 2>/dev/null || true
done

# The volume only copies the image's folders when it is new; recreate any missing ones
mkdir -p "$HOME"/.persist/{cache,uv,claude,codex,copilot,.venv}
# The shared cache volumes keep the owner they were created with
sudo chown vscode:vscode /cache/uv /cache/npm

echo "Setting up zsh"
mkdir -p /home/vscode/.mcp
cp "$WORKSPACE"/.devcontainer/.zsh_plugins.txt "$HOME"/.zsh_plugins.txt
cp "$WORKSPACE"/.devcontainer/.zshrc "$HOME"/.zshrc
# Clone the plugins now (in parallel), so the first terminal opens without a delay
zsh -i -c exit >/dev/null 2>&1 &
zsh_pid=$!

# Installs Python, syncs deps, builds the pre-commit envs and migrates the database
echo "Initializing project"
task init

wait "$zsh_pid" || echo "zsh plugin setup failed; the first terminal retries it"

# Only hints: the vault runs on the host, and signing in is interactive; neither
# may block the container build
if ! curl -fsS --max-time 3 --cacert /vault-certs/ca.pem "${APPKIT_VAULT_URL:-https://host.container.internal:8443}/healthz" >/dev/null 2>&1; then
	echo "Hint: the secret store does not answer. On the Mac start appkit-vault and run 'task vault:host-dns'"
elif [ ! -s "${APPKIT_VAULT_CONFIG_DIR:-$HOME/.config/appkit/vault}/credentials.json" ]; then
	echo "Hint: run 'appkit-secrets login' to unlock the secret store"
fi
