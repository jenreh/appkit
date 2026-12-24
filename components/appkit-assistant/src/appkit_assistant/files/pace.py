"""Stay below a provider's limit of texts per minute."""

import asyncio
import time
from collections import deque
from typing import Final

_MINUTE_S: Final = 61.0
"""A second longer, because requests take different times to arrive."""


class Pace:
    """Allows ``limit`` texts within any minute, in this process."""

    def __init__(self, limit: int, *, window_s: float = _MINUTE_S) -> None:
        self.limit = limit
        self._window_s = window_s
        self._taken: deque[tuple[float, int]] = deque()

    def try_take(self, count: int) -> bool:
        """Reserve ``count`` texts now, or nothing if they do not fit."""
        expired = time.monotonic() - self._window_s
        while self._taken and self._taken[0][0] <= expired:
            self._taken.popleft()
        if sum(taken for _, taken in self._taken) + count > self.limit:
            return False
        self._taken.append((time.monotonic(), count))
        return True

    async def take(self, count: int) -> None:
        """Wait until ``count`` texts fit.

        Raises:
            ValueError: If ``count`` is above the limit.
        """
        if count > self.limit:
            raise ValueError("More texts than the limit")
        while not self.try_take(count):
            oldest = self._taken[0][0]
            await asyncio.sleep(max(oldest + self._window_s - time.monotonic(), 0.001))


__all__ = ["Pace"]
