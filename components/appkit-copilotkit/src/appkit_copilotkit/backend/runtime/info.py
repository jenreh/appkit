"""The ``GET /info`` discovery document of the CopilotKit runtime."""

from typing import Any

from appkit_copilotkit.backend.runtime.registry import AgentRegistry
from appkit_copilotkit.constants import COPILOTKIT_VERSION, RUNTIME_MODE_SSE

AGENT_CLASS_NAME = "PydanticAIAgent"


def build_runtime_info(registry: AgentRegistry) -> dict[str, Any]:
    """Build the ``/info`` reply, mirroring ``@copilotkit/runtime`` in SSE mode.

    Features this runtime does not implement (threads, suggestions,
    transcription, A2UI, OpenGenerativeUI) are reported as off, so the
    client never calls their routes.
    """
    return {
        "version": COPILOTKIT_VERSION,
        "agents": {
            reg.agent_id: {
                "name": reg.name,
                "description": reg.description,
                "className": AGENT_CLASS_NAME,
            }
            for reg in registry
        },
        "audioFileTranscriptionEnabled": False,
        "mode": RUNTIME_MODE_SSE,
        "threadEndpoints": {
            "list": False,
            "inspect": False,
            "mutations": False,
            "realtimeMetadata": False,
        },
        "suggestions": False,
        "a2uiEnabled": False,
        "openGenerativeUIEnabled": False,
        "telemetryDisabled": True,
    }
