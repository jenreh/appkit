"""Report the token usage of runs, for example to a billing service."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from pydantic_ai.usage import RequestUsage


@dataclass(frozen=True)
class RunUsageReport:
    """Usage of one run on a model with tracking switched on."""

    user_id: int
    thread_id: str
    model_id: str
    model_name: str
    provider: str
    """The model's type, with ``_azure`` appended for Azure deployments."""
    usage: RequestUsage


UsageHook = Callable[[RunUsageReport], Awaitable[None]]
