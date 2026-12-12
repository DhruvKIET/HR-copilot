# Starts the Vite dev server on http://127.0.0.1:5173 (proxies /api to :8000)
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
Push-Location (Join-Path $root "frontend")
try {
    npm run dev
}
finally {
    Pop-Location
}
