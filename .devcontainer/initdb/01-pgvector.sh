#!/bin/bash
# Runs once, when the database volume is created.
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
    --command "CREATE EXTENSION IF NOT EXISTS vector"
