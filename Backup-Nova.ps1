[CmdletBinding()]
param(
    [ValidateSet('List', 'Create', 'Verify', 'Copy', 'Restore')][string]$Action = 'List',
    [string]$Destination,
    [string]$Name,
    [ValidateRange(1024, 65535)][int]$Port = 8765,
    [switch]$Approve
)

# Backups are local folders beside Nova's database (default %LOCALAPPDATA%\Nova\backups).
# Restore replaces Nova's data, so it requires Nova to be stopped and the owner's confirmation.
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$Python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $Python)) {
    throw 'Run Setup-Nova.ps1 first.'
}
if ($Action -in 'Verify', 'Copy', 'Restore' -and -not $Name) {
    throw 'Pass -Name with a backup name shown by -Action List.'
}

$Arguments = @($Action.ToLowerInvariant())
if ($Name) { $Arguments += $Name }
if ($Action -eq 'Copy') {
    if (-not $Destination) { throw 'Pass -Destination with a folder on another drive, for example E:\NovaBackups.' }
    $Arguments += $Destination
}

if ($Action -eq 'Restore') {
    $Running = $null
    try {
        $Running = Invoke-RestMethod "http://127.0.0.1:$Port/api/health" -TimeoutSec 1
    } catch {
        # No response means Nova is stopped on this port.
    }
    if ($Running.app -eq 'Nova') {
        throw "Nova is running on port $Port. Stop it with Ctrl+C in its window, then run the restore again."
    }
    if (-not $Approve) {
        Write-Host "This replaces Nova's current data with backup $Name."
        Write-Host 'Nova verifies the backup first and keeps a copy of your current data.'
        $Answer = Read-Host 'Type RESTORE to continue'
        if ($Answer -cne 'RESTORE') {
            Write-Host 'Restore cancelled. Nothing changed.'
            return
        }
    }
    $Arguments += '--approve'
}

& $Python -m backend.backup @Arguments
if ($LASTEXITCODE -ne 0) {
    exit $LASTEXITCODE
}
