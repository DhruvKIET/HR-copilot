# Runs the pytest suite and the golden-set evaluation, then reports both.
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root "backend\.venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    throw "Backend virtualenv not found. Run .\scripts\setup.ps1 first."
}

Push-Location (Join-Path $root "backend")
try {
    $env:PYTHONIOENCODING = "utf-8"

    Write-Host "== pytest ==" -ForegroundColor Cyan
    & $python -m pytest tests -q
    if ($LASTEXITCODE -ne 0) { throw "pytest failed." }

    Write-Host ""
    Write-Host "== golden-set evaluation ==" -ForegroundColor Cyan
    & $python eval\run_eval.py
    if ($LASTEXITCODE -ne 0) { throw "Evaluation failed." }
}
finally {
    Pop-Location
}
