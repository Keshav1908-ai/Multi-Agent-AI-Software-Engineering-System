# Run backend and frontend test suites.
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
Push-Location (Join-Path $Root 'backend')
try { & .\.venv\Scripts\python.exe -m pytest -q; if ($LASTEXITCODE) { throw 'backend tests failed' } } finally { Pop-Location }
Push-Location (Join-Path $Root 'frontend')
try {
    node node_modules/typescript/bin/tsc -b; if ($LASTEXITCODE) { throw 'type check failed' }
    node node_modules/vitest/vitest.mjs run; if ($LASTEXITCODE) { throw 'frontend tests failed' }
} finally { Pop-Location }
