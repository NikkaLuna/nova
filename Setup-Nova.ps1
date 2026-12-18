[CmdletBinding()]
param([switch]$WithTests)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot

function Invoke-SetupStep {
    param([string]$Program, [Parameter(ValueFromRemainingArguments)] [string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "Setup failed while running $Program (exit $LASTEXITCODE)."
    }
}

$Python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $Python)) {
    if (Get-Command py.exe -ErrorAction SilentlyContinue) {
        Invoke-SetupStep py.exe -3.12 -m venv .venv
    } elseif (Get-Command python.exe -ErrorAction SilentlyContinue) {
        Invoke-SetupStep python.exe -c 'import sys; sys.exit("Install Python 3.12 first.") if sys.version_info[:2] != (3, 12) else None'
        Invoke-SetupStep python.exe -m venv .venv
    } else {
        throw 'Install Python 3.12, then reopen PowerShell and run setup again.'
    }
}

if (-not (Get-Command npm.cmd -ErrorAction SilentlyContinue)) {
    throw 'Install Node.js 22, then reopen PowerShell and run setup again.'
}

$Requirements = if ($WithTests) { 'requirements-test.txt' } else { 'requirements.txt' }
Invoke-SetupStep $Python -m pip install --disable-pip-version-check -r $Requirements

Push-Location -LiteralPath (Join-Path $PSScriptRoot 'frontend')
try {
    Invoke-SetupStep npm.cmd ci --no-audit --no-fund
    Invoke-SetupStep npm.cmd run build
} finally {
    Pop-Location
}
Write-Host 'Setup complete. Run Start-Nova.ps1 to open Nova.'
