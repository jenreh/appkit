"""In-memory thread ownership and active-run broadcasting.

Each run is driven by a background task that publishes encoded SSE frames to
an ``ActiveRun``. The ``/run`` response and any ``/connect`` request subscribe
to it: a late subscriber first gets the frames buffered so far, then follows
live. The run keeps going when the ``/run`` client disconnects; ``/stop``
cancels it.

Single-process only: with several workers, a stop or connect request may
reach a worker that does not hold the run. Multi-worker tracking is a
follow-up.
"""

import asyncio
import logging
from collections import OrderedDict
from collections.abc import AsyncIterator
from dataclasses import dataclass, field

from pydantic_ai import CancellationToken

logger = logging.getLogger(__name__)

KEEP_ALIVE_FRAME = ": keep-alive\n\n"
# A chat that comes back to a longer answer sees it only when it is complete.
DEFAULT_MAX_FRAMES = 50_000
DEFAULT_MAX_THREADS = 10_000

_END = None


class ThreadAccessDeniedError(Exception):
    """The thread belongs to another user."""


@dataclass(eq=False)
class ActiveRun:
    """Frames of one running agent run, fanned out to subscribers."""

    token: CancellationToken = field(default_factory=CancellationToken)
    max_frames: int = DEFAULT_MAX_FRAMES
    replayable: bool = True
    done: bool = False
    task: asyncio.Task[None] | None = None
    _frames: list[str] = field(default_factory=list)
    _subscribers: set[asyncio.Queue[str | None]] = field(default_factory=set)

    def publish(self, frame: str) -> None:
        if self.replayable:
            if len(self._frames) < self.max_frames:
                self._frames.append(frame)
            else:
                logger.debug("Run buffer full; connect replay disabled")
                self.replayable = False
                self._frames.clear()
        for queue in self._subscribers:
            queue.put_nowait(frame)

    def close(self) -> None:
        self.done = True
        for queue in self._subscribers:
            queue.put_nowait(_END)

    async def stream(
        self, *, replay: bool, keep_alive_s: float | None = None
    ) -> AsyncIterator[str]:
        """Yield the run's frames, with keep-alive comments while idle.

        ``replay`` first yields the frames published so far.
        """
        queue: asyncio.Queue[str | None] = asyncio.Queue()
        backlog = list(self._frames) if replay else []
        if self.done:
            queue.put_nowait(_END)
        self._subscribers.add(queue)
        try:
            for frame in backlog:
                yield frame
            while True:
                try:
                    frame = await asyncio.wait_for(queue.get(), keep_alive_s)
                except TimeoutError:
                    yield KEEP_ALIVE_FRAME
                    continue
                if frame is _END:
                    return
                yield frame
        finally:
            self._subscribers.discard(queue)


@dataclass
class RunTracker:
    max_threads: int = DEFAULT_MAX_THREADS
    _owners: OrderedDict[str, int] = field(default_factory=OrderedDict)
    _active: dict[str, ActiveRun] = field(default_factory=dict)

    def owner(self, thread_id: str) -> int | None:
        return self._owners.get(thread_id)

    def claim(self, thread_id: str, user_id: int) -> None:
        """Bind a thread to its first user; reject any other user."""
        owner = self._owners.setdefault(thread_id, user_id)
        if owner != user_id:
            raise ThreadAccessDeniedError(thread_id)
        self._owners.move_to_end(thread_id)
        self._evict_idle_threads()

    def _evict_idle_threads(self) -> None:
        """Forget the least recently used threads without an active run."""
        excess = len(self._owners) - self.max_threads
        if excess <= 0:
            return
        idle = [t for t in self._owners if t not in self._active][:excess]
        for thread_id in idle:
            del self._owners[thread_id]

    def check_access(self, thread_id: str, user_id: int) -> None:
        """Raise if the thread is owned by another user (without claiming it)."""
        owner = self._owners.get(thread_id)
        if owner is not None and owner != user_id:
            raise ThreadAccessDeniedError(thread_id)

    def start(self, thread_id: str, user_id: int) -> ActiveRun:
        self.claim(thread_id, user_id)
        previous = self._active.get(thread_id)
        if previous is not None and not previous.done:
            logger.debug("New run replaces active run: thread=%s", thread_id)
            previous.token.cancel()
        run = ActiveRun()
        self._active[thread_id] = run
        logger.debug("Run started: thread=%s", thread_id)
        return run

    def finish(self, thread_id: str, run: ActiveRun) -> None:
        run.close()
        if self._active.get(thread_id) is run:
            del self._active[thread_id]
        logger.debug("Run finished: thread=%s", thread_id)

    def stop(self, thread_id: str, user_id: int) -> bool:
        """Cancel the thread's active run. Returns whether one was running."""
        self.check_access(thread_id, user_id)
        run = self._active.get(thread_id)
        if run is None:
            return False
        run.token.cancel()
        logger.debug("Run stop requested: thread=%s", thread_id)
        return True

    def active(self, thread_id: str) -> ActiveRun | None:
        return self._active.get(thread_id)

    def is_running(self, thread_id: str) -> bool:
        return thread_id in self._active
