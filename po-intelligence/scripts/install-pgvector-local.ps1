#Requires -RunAsAdministrator
$ErrorActionPreference = "Stop"

$src = Join-Path $env:TEMP "pgvector-pg16"
$pg = "C:\Program Files\PostgreSQL\16"

if (-not (Test-Path "$src\lib\vector.dll")) {
  throw "Missing extracted files at $src - re-run download first."
}
if (-not (Test-Path $pg)) {
  throw "PostgreSQL 16 not found at $pg"
}

Copy-Item "$src\lib\vector.dll" "$pg\lib\vector.dll" -Force
Copy-Item "$src\share\extension\*" "$pg\share\extension\" -Force

if (Test-Path "$src\include") {
  New-Item -ItemType Directory -Force -Path "$pg\include\server\extension\vector" | Out-Null
  Copy-Item "$src\include\server\extension\vector\*" "$pg\include\server\extension\vector\" -Force -ErrorAction SilentlyContinue
}

Write-Host "Installed pgvector files into $pg"

$svc = Get-Service -Name "postgresql*" -ErrorAction SilentlyContinue | Select-Object -First 1
if ($svc) {
  Write-Host "Restarting service $($svc.Name)..."
  Restart-Service -Name $svc.Name -Force
  Start-Sleep -Seconds 3
  Write-Host "Service status: $((Get-Service -Name $svc.Name).Status)"
} else {
  Write-Host "No postgresql* Windows service found - restart Postgres manually if needed."
}

Write-Host "DONE"
