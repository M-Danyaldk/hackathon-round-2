$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
$node = Get-Command node.exe -ErrorAction SilentlyContinue
$npm = Get-Command npm.cmd -ErrorAction SilentlyContinue
if (!$node -or !$npm) { throw 'Install Node.js 22 or newer, then reopen PowerShell.' }
& $node.Source -e "process.exit(Number(process.versions.node.split('.')[0]) < 22 ? 1 : 0)"
if ($LASTEXITCODE -ne 0) { throw 'KiryanaOS WhatsApp requires Node.js 22 or newer.' }
if (!(Test-Path .env)) {
    if (!(Test-Path .env.example)) { throw 'Create .env from the project configuration template first.' }
    Copy-Item -LiteralPath .env.example -Destination .env
}
$python = Join-Path (Get-Location) '.venv\Scripts\python.exe'
if (!(Test-Path -LiteralPath $python)) {
    $pythonCommand = Get-Command python.exe -ErrorAction SilentlyContinue
    $versionArgs = @()
    if (!$pythonCommand) {
        $pythonCommand = Get-Command py.exe -ErrorAction SilentlyContinue
        $versionArgs = @('-3')
    }
    if (!$pythonCommand) { throw 'Install Python 3.10 or newer, then reopen PowerShell.' }
    & $pythonCommand.Source @versionArgs -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the project virtual environment.' }
}
& $python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"
if ($LASTEXITCODE -ne 0) { throw 'Use Python 3.10 or newer for the project virtual environment.' }
& $python -m pip install -r backend/requirements.txt -r backend/requirements-voice.txt
if ($LASTEXITCODE -ne 0) { throw 'Python dependency installation failed.' }

& $python -c "import os,sys; from pathlib import Path; from dotenv import dotenv_values; p=os.environ.get('CHROMIUM_PATH',dotenv_values('.env').get('CHROMIUM_PATH')) or ''; sys.exit(0 if p and Path(p).is_file() else 2 if p else 1)"
switch ($LASTEXITCODE) {
    0 { Write-Host 'Using the browser configured in CHROMIUM_PATH.' }
    1 {
        & $python -m playwright install chromium
        if ($LASTEXITCODE -ne 0) { throw 'Chromium installation failed.' }
    }
    2 { throw 'CHROMIUM_PATH does not point to an installed browser. Set the executable path in .env, or leave it blank to use Playwright Chromium.' }
    default { throw 'Could not check the invoice browser configuration.' }
}
Push-Location frontend
try {
    & $npm.Source ci
    if ($LASTEXITCODE -ne 0) { throw 'Frontend dependency installation failed.' }
    & $npm.Source run build
    if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed.' }
} finally { Pop-Location }

Push-Location whatsapp
try {
    & $npm.Source ci
    if ($LASTEXITCODE -ne 0) { throw 'WhatsApp dependency installation failed.' }
} finally { Pop-Location }

Write-Host 'Setup complete. Run .\scripts\start.ps1 -WithWhatsApp to start the dashboard and bridge.'
