# Run the app. Default: FastAPI serves the API and the built dashboard on :8000.
# -Dev: backend with reload on :8000 plus the Vite dev server on :5173.
param([switch]$Dev, [string]$BindHost = '127.0.0.1', [int]$Port = 8000)
$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Backend = Join-Path $Root 'backend'
$Python = Join-Path $Backend '.venv\Scripts\python.exe'

if ($Dev) {
    $back = Start-Process -FilePath $Python -WorkingDirectory $Backend -PassThru -NoNewWindow `
        -ArgumentList '-m', 'uvicorn', 'app.main:app', '--host', $BindHost, '--port', $Port, '--reload', '--reload-dir', 'app'
    try {
        Push-Location (Join-Path $Root 'frontend')
        node node_modules/vite/bin/vite.js
    } finally {
        Pop-Location
        if (-not $back.HasExited) { Stop-Process -Id $back.Id -Force }
    }
} else {
    Push-Location $Backend
    try { & $Python -m uvicorn app.main:app --host $BindHost --port $Port } finally { Pop-Location }
}
