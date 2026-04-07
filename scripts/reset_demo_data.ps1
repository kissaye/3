param(
  [switch]$Backup,
  [switch]$EmptyOnly,
  [switch]$Regenerate = $true
)

$ErrorActionPreference = "Stop"

function Stop-UvicornDemo {
  try {
    $uv = Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match "uvicorn\\s+src\\.api_server:app" }
    foreach ($p in ($uv | Select-Object -ExpandProperty ProcessId)) {
      try { Stop-Process -Id $p -Force -ErrorAction Stop | Out-Null } catch {}
    }
  } catch {}
}

Set-Location (Split-Path -Parent $PSScriptRoot)

if (!(Test-Path ".\\.venv\\Scripts\\python.exe")) {
  Write-Host "[ERROR] Missing .venv. Create it and install requirements first." -ForegroundColor Red
  Write-Host "  python -m venv .venv"
  Write-Host "  .\\.venv\\Scripts\\python -m pip install -r requirements.txt"
  exit 1
}

Stop-UvicornDemo

if ($EmptyOnly) {
  $Regenerate = $false
}

if ($Backup) {
  $stamp = (Get-Date).ToString("yyyyMMdd_HHmmss")
  $dst = Join-Path "archive_unused" ("reset_backup_" + $stamp)
  New-Item -ItemType Directory -Path $dst -Force | Out-Null
  if (Test-Path "data") { Copy-Item "data" (Join-Path $dst "data") -Recurse -Force }
  if (Test-Path "reports") { Copy-Item "reports" (Join-Path $dst "reports") -Recurse -Force }
  Write-Host "Backup saved to: $dst" -ForegroundColor Cyan
}

# Delete generated data (keep knowledge_raw as it is input materials, not generated runtime data)
if (Test-Path "data") {
  Get-ChildItem "data" -File -Filter "*.csv" -Force -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
  if (Test-Path "data\\app.db") { Remove-Item "data\\app.db" -Force }
  if (Test-Path "data\\uploads") { Remove-Item "data\\uploads" -Recurse -Force -ErrorAction SilentlyContinue }
}

# Delete generated reports
if (Test-Path "reports") {
  Get-ChildItem "reports" -File -Force -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
}

Write-Host "Demo data cleared (CSV/DB/uploads/reports)." -ForegroundColor Green

if ($Regenerate) {
  Write-Host "Regenerating fresh demo data using current configs/app_config.yaml ..." -ForegroundColor Cyan
  & .\\.venv\\Scripts\\python.exe src\\main.py --phase all
  Write-Host "Regenerate completed." -ForegroundColor Green
} else {
  # Recreate empty DB schema so backend can start without errors.
  & .\\.venv\\Scripts\\python.exe -c "import sys; sys.path.insert(0,'src'); from db import init_db; init_db('data/app.db'); print('empty db initialized')"
}
