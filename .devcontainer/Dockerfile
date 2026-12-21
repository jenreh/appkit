ARG VARIANT=3.14-trixie
FROM mcr.microsoft.com/devcontainers/python:${VARIANT} AS base

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1

# The base image can ship a stale Yarn apt repo whose GPG key has expired, which
# makes `apt-get update` fail (exit 100) and breaks devcontainer feature installs
# (e.g. common-utils). We don't use this repo, so remove it.
RUN rm -f /etc/apt/sources.list.d/yarn.list

# Install uv (Astral) — Python package/project manager
COPY --from=ghcr.io/astral-sh/uv:0.14.0@sha256:63f073253f2826c7776cfd6072c08003422c4ada0ed87c7edc734ad2358f2c7f /uv /uvx /usr/local/bin/

# Install go-task — task runner used via Taskfile.dist.yml. The release archive is
# verified against a pinned checksum instead of piping an installer into a shell.
ARG TASK_VERSION=3.55.0
RUN set -eu; \
    arch="$(dpkg --print-architecture)"; \
    case "$arch" in \
        amd64) sha256=82ed42072d958476ee5da1619366bcc6bff06cc567eb1403e83be3b03a21dd03 ;; \
        arm64) sha256=6dadcfe592c04b1ac4cbb3175cf4388a61e01359ce699164a2ddf441a50d36db ;; \
        *) echo "Unsupported architecture: $arch" >&2; exit 1 ;; \
    esac; \
    curl --fail --silent --show-error --location --output /tmp/task.tar.gz \
        "https://github.com/go-task/task/releases/download/v${TASK_VERSION}/task_linux_${arch}.tar.gz"; \
    echo "$sha256  /tmp/task.tar.gz" | sha256sum --check --strict -; \
    tar -xzf /tmp/task.tar.gz -C /usr/local/bin task; \
    rm /tmp/task.tar.gz

# Shell: antidote plugin manager, starship prompt, fzf and zoxide (Debian's are too
# old). The plugins are listed in .devcontainer/.zsh_plugins.txt. Archives are
# verified against pinned checksums; antidote is cloned at a pinned commit.
ARG FZF_VERSION=0.76.0
ARG ZOXIDE_VERSION=0.11.0
ARG STARSHIP_VERSION=1.28.1
ARG ANTIDOTE_COMMIT=db7fc72fe4def06248893584f43857c0858a7a3e
RUN set -eu; \
    arch="$(dpkg --print-architecture)"; \
    case "$arch" in \
        amd64) triple=x86_64-unknown-linux-musl; \
               fzf_sha=7eb7b8db41cd3d996979cc816e79221613aa841ab895943b4156fca44177d4a5; \
               zoxide_sha=566b8401ac2bf1bb8e3c7f823fc7061624b86ad330862ba99bcebd478dce19b0; \
               starship_sha=e37c84a07c3ed34da273934c2474380ddac1f1c67a6593051e8a938b04e3e168 ;; \
        arm64) triple=aarch64-unknown-linux-musl; \
               fzf_sha=1c392676742a34bbadbfd8d8b5223836016a6da9afdc35e6785e32d57d5e85b4; \
               zoxide_sha=e45793bd38b9ef8aedfda080180a8e34a34ff09a66b0c01f4c610d7ef0ee1bf5; \
               starship_sha=d75976c3c9dc52da148657e7615ac04f7aa93ae0c87e5c67cd938e252812bdb4 ;; \
        *) echo "Unsupported architecture: $arch" >&2; exit 1 ;; \
    esac; \
    fetch() { \
        curl --fail --silent --show-error --location --output /tmp/tool.tar.gz "$1"; \
        echo "$2  /tmp/tool.tar.gz" | sha256sum --check --strict -; \
        tar -xzf /tmp/tool.tar.gz -C /usr/local/bin "$3"; \
        rm /tmp/tool.tar.gz; \
    }; \
    fetch "https://github.com/junegunn/fzf/releases/download/v${FZF_VERSION}/fzf-${FZF_VERSION}-linux_${arch}.tar.gz" "$fzf_sha" fzf; \
    fetch "https://github.com/ajeetdsouza/zoxide/releases/download/v${ZOXIDE_VERSION}/zoxide-${ZOXIDE_VERSION}-${triple}.tar.gz" "$zoxide_sha" zoxide; \
    fetch "https://github.com/starship/starship/releases/download/v${STARSHIP_VERSION}/starship-${triple}.tar.gz" "$starship_sha" starship; \
    git clone --quiet https://github.com/mattmc3/antidote.git /usr/local/share/antidote; \
    git -C /usr/local/share/antidote checkout --quiet "$ANTIDOTE_COMMIT"

# State that survives rebuilds lives in the dev-state volume, mounted at ~/.persist
# (docker-compose.yml): pre-commit and antidote caches and uv-managed Python and
# tools, plus the logins and plugins of the agent CLIs.
# A new volume copies the image's folders and their owner, so the subfolders exist
# on first start; the home paths are symlinks into it.
# VS Code: only the extensions and the profiles' extension lists. It writes the
# settings from devcontainer.json only when data/Machine/settings.json is missing, so
# keeping that file would hide later changes. Its other state has its own volume.
ARG PERSIST=/home/vscode/.persist
RUN set -eu; \
    mkdir -p /home/vscode/.local/share /home/vscode/.vscode-server/data/User; \
    link() { \
        mkdir -p "${PERSIST}/$1"; \
        rm -rf "/home/vscode/$2"; \
        ln -s "${PERSIST}/$1" "/home/vscode/$2"; \
        chown -h vscode:vscode "/home/vscode/$2"; \
    }; \
    link cache .cache; \
    link uv .local/share/uv; \
    link claude .claude; \
    link codex .codex; \
    link copilot .copilot; \
    link vscode/extensions .vscode-server/extensions; \
    link vscode/profiles .vscode-server/data/User/profiles; \
    chown -R vscode:vscode "${PERSIST}" /home/vscode/.local /home/vscode/.vscode-server

# Package caches that the dev containers of all projects share. New volumes take over
# the owner of these folders (dev-uv-cache and dev-npm-cache in docker-compose.yml).
RUN install -d -o vscode -g vscode /cache /cache/uv /cache/npm
