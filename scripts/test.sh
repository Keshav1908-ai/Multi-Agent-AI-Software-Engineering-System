#!/usr/bin/env bash
# Run backend and frontend test suites.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT/backend"
if [ -x .venv/bin/python ]; then VPY=.venv/bin/python; else VPY=.venv/Scripts/python; fi
"$VPY" -m pytest -q
cd "$ROOT/frontend"
node node_modules/typescript/bin/tsc -b
node node_modules/vitest/vitest.mjs run
