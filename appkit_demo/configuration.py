"""Settings of the app, in the section ``app`` if it runs alone."""

from appkit_assistant.configuration import AssistantConfig
from appkit_commons.configuration.base import BaseConfig
from appkit_copilotkit.configuration import CopilotKitConfig
from appkit_imagecreator.configuration import ImageGeneratorConfig


class AppkitConfig(BaseConfig):
    imagegenerator: ImageGeneratorConfig | None = None
    assistant: AssistantConfig | None = None
    copilotkit: CopilotKitConfig | None = None
