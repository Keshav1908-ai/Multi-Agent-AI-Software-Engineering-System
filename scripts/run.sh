#!/usr/bin/env bash
# Run the app. Default: FastAPI serves the API and the built dashboard on :8000.
# --dev: backend with reload on :8000 plus the Vite dev server on :5173.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/backend"
if [ -x .venv/bin/python ]; then VPY=.venv/bin/python; else VPY=.venv/Scripts/python; fi
HOST="${HOST:-127.0.0.1}"; PORT="${PORT:-8000}"

if [ "${1:-}" = "--dev" ]; then
  "$VPY" -m uvicorn app.main:app --host "$HOST" --port "$PORT" --reload --reload-dir app &
  BACK=$!
  trap 'kill $BACK 2>/dev/null || true' EXIT
  cd "$ROOT/frontend" && node node_modules/vite/bin/vite.js
else
  exec "$VPY" -m uvicorn app.main:app --host "$HOST" --port "$PORT"
fi
