"""alembic/env.py fits the app: its logging and its column types."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).parents[2]

# Offline mode with no migrations to run needs no database.
RUN_ENV = """
import logging

from alembic.config import Config
from alembic.runtime.environment import EnvironmentContext
from alembic.script import ScriptDirectory

app_logger = logging.getLogger("appkit_demo.example")
config = Config("alembic.ini", ini_section="old")
script = ScriptDirectory.from_config(config)
with EnvironmentContext(config, script, fn=lambda *_: [], as_sql=True):
    script.run_env()
"""

LOG = """
for name in (
    "alembic.ddl.postgresql",
    "alembic.autogenerate.compare.types",
    "alembic.autogenerate.compare.constraints",
):
    logging.getLogger(name).info("hidden %s", name)
logging.getLogger("alembic.ddl.postgresql").warning("shown warning")
app_logger.info("shown app message")
"""

PRINT_VECTOR_TYPES = """
from sqlalchemy.dialects.postgresql.base import ischema_names

vector = ischema_names.get("vector")
print("recognized" if vector and vector() and vector(1536) else "unknown")
"""


def _run_env_and(code: str) -> str:
    """Runs env.py in a process of its own, as it changes global state."""
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", RUN_ENV + code],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def test_applies_the_logging_configuration_of_the_app() -> None:
    output = _run_env_and(LOG)

    assert "hidden" not in output
    assert "shown warning" in output
    assert "shown app message" in output


def test_recognizes_vector_columns_with_and_without_a_dimension() -> None:
    assert "recognized" in _run_env_and(PRINT_VECTOR_TYPES).splitlines()
