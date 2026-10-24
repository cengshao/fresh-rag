# Quality gate for Windows (same commands as scripts/quality.sh).
# Usage:
#   powershell -ExecutionPolicy Bypass -File scripts/quality.ps1
#   powershell -ExecutionPolicy Bypass -File scripts/quality.ps1 -Scope backend
# NOTE: keep this file ASCII-only, PowerShell 5.1 reads BOM-less UTF-8 as ANSI.

param([ValidateSet('all', 'backend', 'frontend')][string]$Scope = 'all')

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $PSScriptRoot
$Py = Join-Path $Root 'backend\.venv\Scripts\python.exe'
if (-not (Test-Path $Py)) { $Py = 'python' }

function Invoke-Step {
  param([string]$Label, [scriptblock]$Action)
  Write-Host "== $Label ==" -ForegroundColor Cyan
  & $Action
  if ($LASTEXITCODE -ne 0) { throw "$Label failed (exit=$LASTEXITCODE)" }
}

function Run-Backend {
  Push-Location (Join-Path $Root 'backend')
  try {
    Invoke-Step 'backend: ruff' { & $Py -m ruff check app }
    Invoke-Step 'backend: mypy (core modules)' { & $Py -m mypy app/core app/schemas --follow-imports=skip }
    Invoke-Step 'backend: pytest + coverage' { & $Py -m pytest -q --cov=app --cov-report=term-missing:skip-covered }
    Invoke-Step 'backend: schema check' { & $Py -m app.cli init-db; & $Py -m app.cli db-check }
  } finally {
    Pop-Location
  }
}

function Run-Frontend {
  foreach ($app in @('admin-web', 'h5-web')) {
    Push-Location (Join-Path $Root $app)
    try {
      Invoke-Step "$app : typecheck" { npm run typecheck }
      Invoke-Step "$app : eslint" { npm run lint }
      Invoke-Step "$app : vitest" { npm run test }
    } finally {
      Pop-Location
    }
  }
}

switch ($Scope) {
  'backend' { Run-Backend }
  'frontend' { Run-Frontend }
  default {
    Run-Backend
    Run-Frontend
  }
}

Write-Host 'quality gate passed' -ForegroundColor Green
