$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
$python = Join-Path (Get-Location) '.venv\Scripts\python.exe'
Push-Location backend
try { & $python -c "from app.ai import get_whisper; get_whisper(); print('Local speech model ready')"; if ($LASTEXITCODE -ne 0) { throw 'Whisper download/load failed' } } finally { Pop-Location }
