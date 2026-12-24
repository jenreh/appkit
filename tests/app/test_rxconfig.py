"""Alembic alone manages the database, Reflex must not check its schema."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parents[2]

# A process of its own, because rxconfig configures the logging of the whole process.
SCRIPT = """
from rxconfig import config

assert config.db_url is None, "db_url is set"
assert config.async_db_url is None, "async_db_url is set"
"""


def test_reflex_does_not_know_the_database() -> None:
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", SCRIPT],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
