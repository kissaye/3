param(
  [int]$Port = 5173
)

$ErrorActionPreference = "Stop"

Write-Host "Serving ./frontend at http://127.0.0.1:$Port (static files)" -ForegroundColor Cyan
Push-Location "frontend"
try {
  # Python 3: static file server
  python -m http.server $Port
} finally {
  Pop-Location
}

