"""One section, ``app.assistant``, holds all settings of the assistant."""

from appkit_assistant.configuration import AssistantConfig, FilesConfig, files_config
from appkit_commons.registry import service_registry


def test_the_file_limits_are_read_from_the_assistant_section() -> None:
    config = AssistantConfig.model_validate(
        {"default_model": "gpt-5-mini", "files": {"max_file_size_mb": 7}}
    )
    service_registry().register(config)
    try:
        assert files_config().max_file_bytes == 7 * 1024 * 1024
    finally:
        service_registry().unregister(AssistantConfig)


def test_files_have_limits_without_settings() -> None:
    assert AssistantConfig().files == FilesConfig()
