"""Version pins and defaults shared by the frontend wrapper and the runtime."""

from typing import Final

COPILOTKIT_VERSION: Final[str] = "1.91.0"
"""Pinned ``@copilotkit/react-core`` version; ``/info`` reports the same value.

Bump only together with a re-captured ``/info`` fixture (tests/fixtures)."""

AG_UI_CLIENT_VERSION: Final[str] = "1.0.5"
"""``@ag-ui/client`` version that ``@copilotkit/react-core`` depends on."""

ZOD_VERSION: Final[str] = "^4.0.0"
"""``zod`` satisfies the react-core peer range ``>=3.25``."""

DEFAULT_PREFIX: Final[str] = "/api/copilotkit"
DEFAULT_AGENT_ID: Final[str] = "default"
RUNTIME_MODE_SSE: Final[str] = "sse"
