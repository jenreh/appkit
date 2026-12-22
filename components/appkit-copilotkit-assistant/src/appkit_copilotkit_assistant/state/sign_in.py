"""The sign-in to an MCP server that a run asked for."""

import json
import logging
from collections.abc import AsyncIterator
from typing import Any, Final

import reflex as rx
from reflex.event import EventSpec

from appkit_assistant.state.mcp_oauth_state import MCP_OAUTH_RESULT_STORAGE_KEY
from appkit_copilotkit_assistant.bridge import retry_last_turn
from appkit_copilotkit_assistant.chat.mcp import selected_servers, sign_in_url
from appkit_copilotkit_assistant.texts import SIGN_IN_FAILED, SIGN_IN_STARTS
from appkit_user.authentication.states import UserSession

logger = logging.getLogger(__name__)

_STARTING_TOAST: Final = "appkit-sign-in-starts"


class McpSignInState(rx.State):
    """The card is open while ``url`` is set."""

    server_name: str = ""
    url: str = ""
    # The callback page writes it from its own window.
    finished: str = rx.LocalStorage(name=MCP_OAUTH_RESULT_STORAGE_KEY, sync=True)
    _server_id: int = 0

    @rx.event(background=True)
    async def ask(self, server_id: str) -> AsyncIterator[EventSpec]:
        """Offer the sign-in to the server that refused the user."""
        async with self:
            session = await self.get_state(UserSession)
            user = await session.authenticated_user
        if user is None or not server_id.isdecimal():
            return
        # The server has to describe itself first, which can take seconds.
        yield rx.toast.loading(SIGN_IN_STARTS, id=_STARTING_TOAST, position="top-right")
        try:
            servers = await selected_servers(user, [int(server_id)])
            if servers:
                url = await sign_in_url(servers[0], user.user_id)
                async with self:
                    self.finished = ""
                    self._server_id = servers[0].id
                    self.server_name = servers[0].name
                    self.url = url
        except Exception:
            logger.exception("No sign-in address for MCP server %s", server_id)
            yield rx.toast.error(SIGN_IN_FAILED, position="top-right")
        finally:
            yield rx.toast.dismiss(_STARTING_TOAST)

    @rx.event
    def start(self) -> Any:
        """Open the sign-in in a window that the callback page can close."""
        window = f"{json.dumps(self.url)}, 'mcp_oauth', 'width=600,height=700'"
        return rx.call_script(f"window.open({window})")

    @rx.event
    def close(self) -> None:
        self.url = ""
        self._server_id = 0

    @rx.event
    def resume(self) -> Any:
        """Ask again after the sign-in; the server checks the new token."""
        self.finished = ""
        if not self._server_id:
            return None
        self.close()
        return retry_last_turn()
