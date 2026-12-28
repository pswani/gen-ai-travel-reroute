#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
uv sync --frozen
# Make the server the foreground process so it receives terminal signals directly.
exec .venv/bin/python -m reroute.launch start
