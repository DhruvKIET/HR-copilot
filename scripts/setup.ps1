# Creates the backend virtualenv, installs dependencies and the frontend packages.
# Usage (from anywhere):  .\scripts\setup.ps1
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$backend = Join-Path $root "backend"
$frontend = Join-Path $root "frontend"
$venvPython = Join-Path $backend ".venv\Scripts\python.exe"

Write-Host "== Enterprise HR Copilot setup ==" -ForegroundColor Cyan

if (-not (Test-Path $venvPython)) {
    $python = Get-Command python -ErrorAction SilentlyContinue
    if (-not $python) {
        throw "Python 3.10+ was not found on PATH. Install Python and retry."
    }
    Write-Host "Creating backend virtualenv..."
    & python -m venv (Join-Path $backend ".venv")
    if ($LASTEXITCODE -ne 0) { throw "Could not create the virtualenv." }
}

Write-Host "Installing backend dependencies..."
& $venvPython -m pip install --upgrade pip --quiet
if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed." }
& $venvPython -m pip install -r (Join-Path $backend "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "Backend dependency install failed." }

Write-Host "Installing frontend dependencies..."
Push-Location $frontend
try {
    npm install --no-audit --no-fund
    if ($LASTEXITCODE -ne 0) { throw "npm install failed." }
}
finally {
    Pop-Location
}

$envPath = Join-Path $root ".env"
if (-not (Test-Path $envPath)) {
    Copy-Item (Join-Path $root ".env.example") $envPath
    Write-Host "Created .env from .env.example (demo defaults)."
}

Write-Host ""
Write-Host "Setup complete." -ForegroundColor Green
Write-Host "  Dev mode:      .\scripts\run-backend.ps1   +   .\scripts\run-frontend.ps1"
Write-Host "  Single server: .\scripts\run-demo.ps1     (builds the UI, serves on :8000)"
Write-Host "  Test:          .\scripts\test.ps1"
