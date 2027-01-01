#!/bin/bash
cd /reflexapp/

# apply database migrations
# databases of the time before the plugin first need the rest of the old revisions
uv run alembic -n old upgrade head && uv run python -m appkit_demo.migrate || exit 1
# start server
uv run reflex run --env prod --single-port &
BACKEND_PID=$!
# Keep the container active
wait
