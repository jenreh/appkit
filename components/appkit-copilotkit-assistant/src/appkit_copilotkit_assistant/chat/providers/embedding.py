"""The embedding model of the file search."""

from pydantic_ai import Embedder
from pydantic_ai.embeddings.openai import OpenAIEmbeddingModel
from pydantic_ai.embeddings.settings import EmbeddingSettings
from pydantic_ai.providers.openai import OpenAIProvider

from appkit_copilotkit_assistant.configuration import EmbeddingConfig
from appkit_copilotkit_assistant.files.index import EmbeddingModel


def embedding_model(config: EmbeddingConfig) -> EmbeddingModel:
    provider = OpenAIProvider(
        api_key=config.api_key.get_secret_value(), base_url=config.base_url
    )
    settings = EmbeddingSettings()
    if config.dimensions:
        settings["dimensions"] = config.dimensions
    model = OpenAIEmbeddingModel(config.model, provider=provider, settings=settings)
    # Vectors of different lengths cannot be compared either.
    name = f"{config.model}:{config.dimensions or 'default'}"
    return EmbeddingModel(name, Embedder(model))
