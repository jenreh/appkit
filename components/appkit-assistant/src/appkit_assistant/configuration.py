from appkit_commons.configuration import BaseConfig


class AssistantConfig(BaseConfig):
    default_model: str = ""
    """Id of the model that is selected first; empty means the first one."""
