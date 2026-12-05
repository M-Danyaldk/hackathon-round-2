$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
$python = Join-Path (Get-Location) '.venv\Scripts\python.exe'
Push-Location backend
try { & $python -m app.seed; if ($LASTEXITCODE -ne 0) { throw 'Seed failed' } } finally { Pop-Location }
