<#
.SYNOPSIS
  Run every service's tests, the agent offline evals, ruff and the frontend build. Non-zero exit on any failure.
#>
param([switch]$SkipFrontend)

$Root = Split-Path -Parent $PSScriptRoot
$Python = Join-Path $Root ".venv\Scripts\python.exe"
$Services = "auth_service", "policy_service", "quote_service", "claims_service", "payment_service", "agent_service"
$failed = @()

function Step($name, [scriptblock]$block) {
  Write-Host "`n=== $name ===" -ForegroundColor Cyan
  & $block
  if ($LASTEXITCODE -ne 0) { $script:failed += $name; Write-Host "FAILED: $name" -ForegroundColor Red }
}

Step "ruff" { & $Python -m ruff check (Join-Path $Root "services") }

foreach ($svc in $Services) {
  $dir = Join-Path $Root "services\$svc"
  if (-not (Test-Path $dir)) { Write-Warning "skip $svc (not found)"; continue }
  Step "pytest $svc" { Push-Location $dir; try { & $Python -m pytest } finally { Pop-Location } }
}

$agentDir = Join-Path $Root "services\agent_service"
if (Test-Path (Join-Path $agentDir "agent_service\evals\run_offline.py")) {
  Step "agent offline evals" { Push-Location $agentDir; try { & $Python -m agent_service.evals.run_offline } finally { Pop-Location } }
}

if (-not $SkipFrontend -and (Test-Path (Join-Path $Root "frontend\package.json"))) {
  Step "frontend build" {
    Push-Location (Join-Path $Root "frontend")
    try { if (-not (Test-Path node_modules)) { npm install }; npm run build } finally { Pop-Location }
  }
}

if ($failed.Count) { Write-Host "`nFAILED: $($failed -join ', ')" -ForegroundColor Red; exit 1 }
Write-Host "`nAll checks passed." -ForegroundColor Green
exit 0
