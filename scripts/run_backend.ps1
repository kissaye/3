param(
  [int]$Port = 8000,
  [string]$HostIp = "127.0.0.1",
  [switch]$KillExisting
)

$ErrorActionPreference = "Stop"

function Import-DotEnvFile {
  param(
    [string]$Path
  )
  if (!(Test-Path $Path)) { return }
  $lines = Get-Content -LiteralPath $Path -ErrorAction SilentlyContinue
  foreach ($line in $lines) {
    $t = ($line | Out-String).Trim()
    if ([string]::IsNullOrWhiteSpace($t)) { continue }
    if ($t.StartsWith("#")) { continue }
    $eq = $t.IndexOf("=")
    if ($eq -lt 1) { continue }
    $k = $t.Substring(0, $eq).Trim()
    $v = $t.Substring($eq + 1).Trim()
    if ([string]::IsNullOrWhiteSpace($k)) { continue }
    # Do not overwrite existing env vars (terminal/session wins).
    if ([string]::IsNullOrWhiteSpace((Get-Item -Path ("Env:\" + $k) -ErrorAction SilentlyContinue).Value)) {
      $env:$k = $v
    }
  }
}

if (!(Test-Path ".\\.venv\\Scripts\\python.exe")) {
  Write-Host "[ERROR] Missing .venv. Create it and install requirements first." -ForegroundColor Red
  Write-Host "  python -m venv .venv"
  Write-Host "  .\\.venv\\Scripts\\python -m pip install -r requirements.txt"
  exit 1
}

# Optionally stop existing demo servers (avoid port conflicts and "old code" issues).
if ($KillExisting) {
  try {
    $uv = Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match "uvicorn\s+src\.api_server:app" }
    foreach ($p in ($uv | Select-Object -ExpandProperty ProcessId)) {
      try { Stop-Process -Id $p -Force -ErrorAction Stop | Out-Null } catch {}
    }
  } catch {}
}

# Auto-load local secrets (DO NOT COMMIT these files).
Import-DotEnvFile ".\\.env.local"
Import-DotEnvFile ".\\.env"
Import-DotEnvFile ".\\configs\\.env.local"

if ([string]::IsNullOrWhiteSpace($env:ZHIPU_API_KEY)) {
  Write-Host "[WARN] ZHIPU_API_KEY is not set. AI endpoints will return missing-key errors." -ForegroundColor Yellow
  Write-Host "PowerShell example:"
  Write-Host '  $env:ZHIPU_API_KEY="YOUR_KEY_HERE"'
}

if ([string]::IsNullOrWhiteSpace($env:NVIDIA_API_KEY)) {
  Write-Host "[WARN] NVIDIA_API_KEY is not set. Vision/multimodal AI will be disabled (or return missing-key errors)." -ForegroundColor Yellow
  Write-Host "PowerShell example:"
  Write-Host '  $env:NVIDIA_API_KEY="YOUR_KEY_HERE"'
}

Write-Host "Starting backend: http://$HostIp`:$Port" -ForegroundColor Cyan
& .\\.venv\\Scripts\\python -m uvicorn src.api_server:app --host $HostIp --port $Port
