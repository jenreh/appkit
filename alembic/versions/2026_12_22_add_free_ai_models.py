"""Offer models of providers with a free tier.

Users see a model once an administrator enters its API key. Cloudflare also
needs the address of the account. Ollama starts inactive because it needs a
running server.

Revision ID: 7c2e5b9a4d16
Revises: 4f8a1c7e2d95
Create Date: 2026-12-22 12:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "7c2e5b9a4d16"  # pragma: allowlist secret
down_revision: str | None = "4f8a1c7e2d95"  # pragma: allowlist secret
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# (model_id, text, processor_type, model)
_MODELS = [
    ("groq-gpt-oss-120b", "GPT-OSS 120B (Groq)", "groq", "openai/gpt-oss-120b"),
    ("groq-gpt-oss-20b", "GPT-OSS 20B (Groq)", "groq", "openai/gpt-oss-20b"),
    ("openrouter-free", "Free Router (OpenRouter)", "openrouter", "openrouter/free"),
    (
        "openrouter-gemma-4-31b",
        "Gemma 4 31B (OpenRouter)",
        "openrouter",
        "google/gemma-4-31b-it:free",
    ),
    (
        "openrouter-nemotron-3-ultra",
        "Nemotron 3 Ultra (OpenRouter)",
        "openrouter",
        "nvidia/nemotron-3-ultra-550b-a55b:free",
    ),
    ("zai-glm-4.7-flash", "GLM 4.7 Flash (Z.ai)", "zai", "glm-4.7-flash"),
    ("zai-glm-4.6v-flash", "GLM 4.6V Flash (Z.ai)", "zai", "glm-4.6v-flash"),
    ("sambanova-gpt-oss-120b", "GPT-OSS 120B (SambaNova)", "sambanova", "gpt-oss-120b"),
    ("sambanova-gemma-4-31b", "Gemma 4 31B (SambaNova)", "sambanova", "gemma-4-31B-it"),
    (
        "cloudflare-gemma-4-26b",
        "Gemma 4 26B (Cloudflare)",
        "cloudflare",
        "@cf/google/gemma-4-26b-a4b-it",
    ),
    (
        "cloudflare-glm-4.7-flash",
        "GLM 4.7 Flash (Cloudflare)",
        "cloudflare",
        "@cf/zai-org/glm-4.7-flash",
    ),
    (
        "cohere-command-a-plus",
        "Command A+ (Cohere)",
        "cohere",
        "command-a-plus-05-2026",
    ),
    ("cohere-command-a", "Command A (Cohere)", "cohere", "command-a-03-2025"),
    ("ollama-gpt-oss-20b", "GPT-OSS 20B (Ollama)", "ollama", "gpt-oss:20b"),
]

_TABLE = sa.table(
    "assistant_ai_models",
    sa.column("model_id", sa.String),
    sa.column("text", sa.String),
    sa.column("icon", sa.String),
    sa.column("model", sa.String),
    sa.column("processor_type", sa.String),
    sa.column("stream", sa.Boolean),
    sa.column("temperature", sa.Float),
    sa.column("supports_tools", sa.Boolean),
    sa.column("supports_attachments", sa.Boolean),
    sa.column("active", sa.Boolean),
    sa.column("requires_role", sa.String),
)


def upgrade() -> None:
    rows = [
        {
            "model_id": model_id,
            "text": text,
            "icon": "codesandbox",
            "model": model,
            "processor_type": provider,
            "stream": True,
            "temperature": 0.05,
            "supports_tools": True,
            "supports_attachments": True,
            "active": provider != "ollama",
            "requires_role": "assistant-basic_models",
        }
        for model_id, text, provider, model in _MODELS
    ]
    # Keeps a row an administrator already added under the same id.
    op.execute(
        postgresql.insert(_TABLE)
        .values(rows)
        .on_conflict_do_nothing(index_elements=["model_id"])
    )


def downgrade() -> None:
    ids = [model_id for model_id, *_ in _MODELS]
    op.execute(sa.delete(_TABLE).where(_TABLE.c.model_id.in_(ids)))
