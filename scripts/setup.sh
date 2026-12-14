#!/usr/bin/env bash
# One-time setup: Python venv + backend deps, frontend deps + production build.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="${PYTHON:-python3}"

cd "$ROOT/backend"
[ -d .venv ] || "$PY" -m venv .venv
if [ -x .venv/bin/python ]; then VPY=.venv/bin/python; else VPY=.venv/Scripts/python; fi
"$VPY" -m pip install --upgrade pip
"$VPY" -m pip install -r requirements.txt

cd "$ROOT/frontend"
npm install
node node_modules/typescript/bin/tsc -b
node node_modules/vite/bin/vite.js build

[ -f "$ROOT/.env" ] || cp "$ROOT/.env.example" "$ROOT/.env"
echo "Setup complete. Start with: scripts/run.sh   (or scripts/run.sh --dev)"
