# Starts the FastAPI backend with auto-reload on http://127.0.0.1:8000
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    throw "Backend virtualenv not found. Run .\scripts\setup.ps1 first."
}

Push-Location (Join-Path $root "backend")
try {
    $env:PYTHONIOENCODING = "utf-8"
    & $python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
}
finally {
    Pop-Location
}
