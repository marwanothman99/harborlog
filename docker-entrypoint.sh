#!/bin/sh
# Initialise/migrate once at container start, then hand over to the CLI.
# The healthcheck stays read-only (doctor) after this.
set -e
/app/.venv/bin/moorwise init >/dev/null
exec /app/.venv/bin/moorwise "$@"
