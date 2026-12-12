# Builds the frontend (if needed) and serves the whole app from FastAPI on :8000
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"
$python = Join-Path $backend ".venv\Scripts\python.exe"
$index = Join-Path $frontend "dist\index.html"

if (-not (Test-Path $python)) {
    throw "Backend virtualenv not found. Run .\scripts\setup.ps1 first."
}

if (-not (Test-Path $index)) {
    Write-Host "Building frontend..."
    Push-Location $frontend
    try {
        npm install --no-audit --no-fund
        if ($LASTEXITCODE -ne 0) { throw "npm install failed." }
        npm run build
        if ($LASTEXITCODE -ne 0) { throw "Frontend build failed." }
    }
    finally {
        Pop-Location
    }
}

Write-Host ""
Write-Host "Enterprise HR Copilot: http://127.0.0.1:8000" -ForegroundColor Green
Write-Host "API docs:              http://127.0.0.1:8000/docs" -ForegroundColor Green
Write-Host ""

Push-Location $backend
try {
    $env:PYTHONIOENCODING = "utf-8"
    & $python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
}
finally {
    Pop-Location
}
