"""Embedding within a limit of texts per minute."""

import asyncio
import time

import pytest

from appkit_copilotkit_assistant.files.pace import Pace


def test_no_more_than_the_limit_goes_out_at_once() -> None:
    pace = Pace(10)
    assert pace.try_take(7)
    assert not pace.try_take(4)
    assert pace.try_take(3)
    assert not pace.try_take(1)


async def test_waiting_ends_when_the_minute_is_over() -> None:
    pace = Pace(10, window_s=0.1)
    started = time.monotonic()
    for _ in range(3):
        await pace.take(10)
    assert 0.2 <= time.monotonic() - started < 1


async def test_two_that_wait_do_not_exceed_the_limit() -> None:
    pace = Pace(10, window_s=0.1)
    started = time.monotonic()
    await asyncio.gather(*(pace.take(6) for _ in range(3)))
    assert time.monotonic() - started >= 0.2


async def test_more_than_the_limit_can_never_be_taken() -> None:
    with pytest.raises(ValueError, match="limit"):
        await Pace(10).take(11)
