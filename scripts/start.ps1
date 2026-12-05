param([switch]$WithWhatsApp)

$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
$root = (Get-Location).Path
$python = Join-Path $root '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $python)) { throw 'Run scripts/setup.ps1 to install the project dependencies.' }
if (!(Test-Path frontend/dist/index.html)) { throw 'Frontend not built. Run scripts/setup.ps1 or npm run build in frontend.' }

$bridge = $null
try {
    if ($WithWhatsApp) {
        $node = Get-Command node.exe -ErrorAction SilentlyContinue
        if (!$node -or !(Test-Path 'whatsapp/node_modules/baileys/package.json')) {
            throw 'Run scripts/setup.ps1 to install the WhatsApp bridge dependencies.'
        }
        $logs = Join-Path $root 'data\whatsapp'
        New-Item -Path $logs -ItemType Directory -Force | Out-Null
        $bridge = Start-Process -FilePath $node.Source -ArgumentList '--env-file-if-exists=../.env','server.js' `
            -WorkingDirectory (Join-Path $root 'whatsapp') -WindowStyle Hidden -PassThru `
            -RedirectStandardOutput (Join-Path $logs 'bridge.stdout.log') `
            -RedirectStandardError (Join-Path $logs 'bridge.stderr.log')
        Write-Host 'Starting the WhatsApp bridge. Connection status appears in the owner dashboard.'
    }
    Write-Host 'Open http://127.0.0.1:8000. Press Ctrl+C to stop.'
    Push-Location backend
    try {
        & $python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
        if ($LASTEXITCODE -ne 0) { throw 'The backend could not start.' }
    } finally { Pop-Location }
} finally {
    if ($bridge -and !$bridge.HasExited) { Stop-Process -Id $bridge.Id -ErrorAction SilentlyContinue }
}
