#!/bin/sh
# Initialise/migrate once at container start, then hand over to the CLI.
# The healthcheck stays read-only (health) after this.
set -e
/app/.venv/bin/harborlog init >/dev/null
exec /app/.venv/bin/harborlog "$@"
