[CmdletBinding()]
param([ValidateRange(1024, 65535)][int]$Port = 8765)

$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$Python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$DataFile = if ($env:NOVA_DB_PATH) { $env:NOVA_DB_PATH } else { Join-Path $env:LOCALAPPDATA 'Nova\phase1-demo.sqlite3' }
if (Test-Path -LiteralPath $Python) { & $Python --version } else { Write-Host 'Python environment missing. Run Setup-Nova.ps1.' }
if (Get-Command node.exe -ErrorAction SilentlyContinue) { & node.exe --version } else { Write-Host 'Node.js missing.' }
Write-Host "Frontend build exists $(Test-Path -LiteralPath 'frontend\dist\index.html')"
Write-Host "Database $DataFile"
Write-Host "Database exists $(Test-Path -LiteralPath $DataFile)"
try {
    $Health = Invoke-RestMethod "http://127.0.0.1:$Port/api/health" -TimeoutSec 2
    Write-Host "Local service $($Health.app) phase $($Health.phase) mode $($Health.mode)"
} catch {
    Write-Host 'Local service is stopped or unavailable. Run Start-Nova.ps1.'
}
