#!/usr/bin/env bash
# One-command local setup + run: creates the venv, installs deps, builds the dashboard, starts the server.
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  command -v uv >/dev/null && uv venv -q .venv || python3 -m venv .venv
fi
if command -v uv >/dev/null; then uv pip install -q -p .venv -e ".[dev]"; else .venv/bin/pip install -q -e ".[dev]"; fi
[ -f config.yaml ] || cp config.example.yaml config.yaml
if [ ! -d frontend/dist ]; then (cd frontend && npm install --silent && npm run build); fi
exec .venv/bin/python -m arbitrage serve "$@"
