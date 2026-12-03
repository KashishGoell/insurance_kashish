<#
.SYNOPSIS
  Run all 6 services (uvicorn, ports 8001-8006) + the Vite frontend (5173) as background jobs.
.EXAMPLE
  .\scripts\dev.ps1          # start
  .\scripts\dev.ps1 -Stop    # stop
  .\scripts\dev.ps1 -NoFrontend
#>
param([switch]$Stop, [switch]$NoFrontend)

$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root ".venv\Scripts\python.exe"
$Services = [ordered]@{
  auth_service = 8001; policy_service = 8002; quote_service = 8003
  claims_service = 8004; payment_service = 8005; agent_service = 8006
}

if ($Stop) {
  Get-Job -Name "ins-*" -ErrorAction SilentlyContinue | Stop-Job -PassThru | Remove-Job
  Write-Host "Stopped insurance dev jobs."
  return
}

if (-not (Test-Path $Python)) { throw "Missing .venv. Run: python -m venv .venv; .\.venv\Scripts\python -m pip install -e services/common anthropic" }

$envVars = @{
  AUTH_URL = "http://localhost:8001"; POLICY_URL = "http://localhost:8002"; QUOTE_URL = "http://localhost:8003"
  CLAIMS_URL = "http://localhost:8004"; PAYMENT_URL = "http://localhost:8005"
  CORS_ORIGINS = "http://localhost:5173"
}

foreach ($svc in $Services.Keys) {
  $port = $Services[$svc]
  $dir = Join-Path $Root "services\$svc"
  if (-not (Test-Path $dir)) { Write-Warning "skip $svc (not found)"; continue }
  Start-Job -Name "ins-$svc" -ArgumentList $Python, $dir, $svc, $port, $envVars -ScriptBlock {
    param($py, $dir, $svc, $port, $vars)
    foreach ($k in $vars.Keys) { Set-Item "env:$k" $vars[$k] }
    Set-Location $dir
    & $py -m uvicorn "$svc.main:app" --port $port --reload 2>&1
  } | Out-Null
  Write-Host ("{0,-16} http://localhost:{1}/docs" -f $svc, $port)
}

if (-not $NoFrontend) {
  $fe = Join-Path $Root "frontend"
  if (Test-Path (Join-Path $fe "package.json")) {
    if (-not (Test-Path (Join-Path $fe "node_modules"))) { Push-Location $fe; npm install; Pop-Location }
    Start-Job -Name "ins-frontend" -ArgumentList $fe -ScriptBlock { param($fe) Set-Location $fe; npm run dev 2>&1 } | Out-Null
    Write-Host "frontend         http://localhost:5173"
  }
}

Write-Host "`nLogs: Receive-Job -Name ins-<name> -Keep    Stop: .\scripts\dev.ps1 -Stop"
Write-Host "Demo admin: admin@insure.local / Admin123!"
