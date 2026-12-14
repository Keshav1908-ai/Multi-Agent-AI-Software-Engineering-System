# One-time setup: Python venv + backend deps, frontend deps + production build.
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Py = if ($env:PYTHON) { $env:PYTHON } else { 'python' }

Push-Location (Join-Path $Root 'backend')
try {
    if (-not (Test-Path '.venv')) { & $Py -m venv .venv; if ($LASTEXITCODE) { throw 'venv creation failed' } }
    & .\.venv\Scripts\python.exe -m pip install --upgrade pip
    & .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    if ($LASTEXITCODE) { throw 'pip install failed' }
} finally { Pop-Location }

Push-Location (Join-Path $Root 'frontend')
try {
    npm install
    if ($LASTEXITCODE) { throw 'npm install failed' }
    node node_modules/typescript/bin/tsc -b
    if ($LASTEXITCODE) { throw 'type check failed' }
    node node_modules/vite/bin/vite.js build
    if ($LASTEXITCODE) { throw 'frontend build failed' }
} finally { Pop-Location }

$EnvFile = Join-Path $Root '.env'
if (-not (Test-Path $EnvFile)) { Copy-Item (Join-Path $Root '.env.example') $EnvFile }
Write-Host 'Setup complete. Start with: .\scripts\run.ps1   (or .\scripts\run.ps1 -Dev)'
