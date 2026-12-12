"""The ``GET /info`` discovery document of the CopilotKit runtime."""

from typing import Any

from appkit_copilotkit.backend.runtime.registry import AgentRegistry
from appkit_copilotkit.constants import COPILOTKIT_VERSION, RUNTIME_MODE_SSE

AGENT_CLASS_NAME = "PydanticAIAgent"


def build_runtime_info(registry: AgentRegistry) -> dict[str, Any]:
    """Build the ``/info`` reply, mirroring ``@copilotkit/runtime`` in SSE mode.

    Features this runtime does not implement (threads, suggestions,
    transcription, OpenGenerativeUI) are reported as off, so the client
    never calls their routes. A2UI is on when an agent has the A2UI tools.
    """
    a2ui_agents = [reg.agent_id for reg in registry if reg.a2ui]
    a2ui = {"enabled": True, "agents": a2ui_agents} if a2ui_agents else None
    info = {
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
        "a2uiEnabled": bool(a2ui_agents),
        "openGenerativeUIEnabled": False,
        "telemetryDisabled": True,
    }
    if a2ui is not None:
        info["a2ui"] = a2ui
    return info
