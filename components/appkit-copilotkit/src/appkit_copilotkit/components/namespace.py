"""All CopilotKit components in one ``rx.ComponentNamespace``.

```python
from appkit_copilotkit import copilotkit as ck

ck(  # the provider
    ck.frontend_tools(...),
    ck.sidebar(agent_id="default"),
    agent_id="default",
)
```
"""

import reflex as rx

from appkit_copilotkit.components.copilotkit import (
    AgentContext,
    CopilotChat,
    CopilotKitProvider,
    CopilotPopup,
    CopilotSidebar,
    FrontendTools,
    ThreadPreload,
)
from appkit_copilotkit.components.hooks import (
    AgentStateSync,
    CardRenderers,
    ChatSuggestions,
    DefaultToolRenderer,
    HumanInTheLoop,
    RunEvents,
    ToolRenderers,
)
from appkit_copilotkit.components.loading import loading_frame


class CopilotKitNamespace(rx.ComponentNamespace):
    """``copilotkit(...)`` is the provider; chats and hooks are its members."""

    provider = staticmethod(CopilotKitProvider.create)
    chat = staticmethod(CopilotChat.create)
    sidebar = staticmethod(CopilotSidebar.create)
    popup = staticmethod(CopilotPopup.create)
    loading_frame = staticmethod(loading_frame)
    thread_preload = staticmethod(ThreadPreload.create)
    frontend_tools = staticmethod(FrontendTools.create)
    agent_context = staticmethod(AgentContext.create)
    agent_state_sync = staticmethod(AgentStateSync.create)
    run_events = staticmethod(RunEvents.create)
    chat_suggestions = staticmethod(ChatSuggestions.create)
    tool_renderers = staticmethod(ToolRenderers.create)
    card_renderers = staticmethod(CardRenderers.create)
    human_in_the_loop = staticmethod(HumanInTheLoop.create)
    default_tool_renderer = staticmethod(DefaultToolRenderer.create)

    __call__ = staticmethod(CopilotKitProvider.create)


copilotkit = CopilotKitNamespace()
