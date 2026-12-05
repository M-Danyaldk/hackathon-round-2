$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
$python = Join-Path (Get-Location) '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $python)) { throw 'Run scripts/setup.ps1 before testing.' }
Push-Location backend
try { & $python -m pytest -q; if ($LASTEXITCODE -ne 0) { throw 'Tests failed' } } finally { Pop-Location }
Push-Location whatsapp
try { npm.cmd test; if ($LASTEXITCODE -ne 0) { throw 'WhatsApp bridge tests failed' } } finally { Pop-Location }
