"""Which threads of a user are answering, and which answers are still unseen.

Kept in memory like the runs themselves, so a restart forgets both.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from ag_ui.core import RunAgentInput, UserMessage


class ThreadStatus(StrEnum):
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


@dataclass(frozen=True, eq=False)
class RunningThread:
    """A thread whose answer is not stored yet."""

    thread_id: str
    question: UserMessage | None
    """The message the run answers, unless an action started the run."""
    properties: Any
    """What the chat sent along, such as the selection. Untrusted."""


@dataclass
class _UserThreads:
    running: dict[str, RunningThread] = field(default_factory=dict)
    unseen: dict[str, ThreadStatus] = field(default_factory=dict)


class ThreadActivity:
    """The state of all users' threads, asked for one user at a time."""

    def __init__(self) -> None:
        self._users: defaultdict[int, _UserThreads] = defaultdict(_UserThreads)

    def start(self, user_id: int, run_input: RunAgentInput) -> RunningThread:
        last = run_input.messages[-1] if run_input.messages else None
        run = RunningThread(
            run_input.thread_id,
            last if isinstance(last, UserMessage) else None,
            run_input.forwarded_props,
        )
        threads = self._users[user_id]
        threads.running[run.thread_id] = run
        threads.unseen.pop(run.thread_id, None)
        return run

    def finish(self, user_id: int, run: RunningThread, *, failed: bool) -> None:
        """End ``run``, unless a newer run of its thread has replaced it."""
        threads = self._users[user_id]
        if threads.running.get(run.thread_id) is not run:
            return
        del threads.running[run.thread_id]
        threads.unseen[run.thread_id] = (
            ThreadStatus.FAILED if failed else ThreadStatus.DONE
        )

    def mark_seen(self, user_id: int, thread_id: str) -> None:
        """The user looks at the thread, or it is gone."""
        if user_id in self._users:
            self._users[user_id].unseen.pop(thread_id, None)

    def find(self, user_id: int, thread_id: str) -> RunningThread | None:
        """The run of the user's thread, if there is one."""
        return next(
            (run for run in self.running(user_id) if run.thread_id == thread_id), None
        )

    def running(self, user_id: int) -> list[RunningThread]:
        """The user's running threads, last started first."""
        if user_id not in self._users:
            return []
        return list(reversed(self._users[user_id].running.values()))

    def statuses(self, user_id: int) -> dict[str, ThreadStatus]:
        """The threads that run or ended unseen; all others are idle."""
        if user_id not in self._users:
            return {}
        threads = self._users[user_id]
        return threads.unseen | dict.fromkeys(threads.running, ThreadStatus.RUNNING)
